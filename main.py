"""Daily job: scrape support articles -> Markdown -> upload only the delta to a Gemini File Search store."""
import argparse
import logging
import os
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dotenv import load_dotenv
from google import genai

import scraper
import store

log = logging.getLogger("job")

UPLOAD_WORKERS = 6   # parallel uploads; keeps a ~400 article run to a few minutes
UPLOAD_ATTEMPTS = 3  # transient API errors do happen, so retry before counting a failure


def run(limit: int | None, dry_run: bool, out_dir: Path) -> int:
    # 1. Scrape and normalize. Files are written to disk because the upload API takes file paths.
    articles = scraper.fetch_articles(limit)
    log.info("scraped %d articles", len(articles))
    out_dir.mkdir(parents=True, exist_ok=True)
    for a in articles:
        (out_dir / a.filename).write_text(a.markdown, encoding="utf-8")

    if dry_run:
        log.info("dry run: wrote %d markdown files to %s", len(articles), out_dir)
        return 0

    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    st = store.get_or_create_store(client, os.environ.get("STORE_NAME", "support-kb"))

    # 2. Diff against what the store already holds (article id -> doc name, hash).
    remote = store.remote_index(client, st.name)

    added = updated = skipped = removed = chunks = failed = 0
    seen = set()
    todo = []
    for a in articles:
        key = str(a.id)
        seen.add(key)
        old = remote.get(key)
        if old and old[1] == a.content_hash:
            skipped += 1  # unchanged: same content hash, nothing to upload
        else:
            todo.append((a, old))

    def sync_one(item):
        a, old = item
        for attempt in range(1, UPLOAD_ATTEMPTS + 1):
            try:
                if old:  # updated article: remove the stale document before re-uploading
                    store.delete(client, old[0])
                    old = None  # already deleted, don't delete twice on a retry
                store.upload(client, st.name, str(out_dir / a.filename), a.filename,
                             a.id, a.content_hash)
                return
            except Exception:
                if attempt == UPLOAD_ATTEMPTS:
                    raise
                time.sleep(2 * attempt)  # simple linear backoff

    # 3. Upload the delta in parallel and tally the outcome per article.
    with ThreadPoolExecutor(max_workers=UPLOAD_WORKERS) as pool:
        for (a, old), fut in [(it, pool.submit(sync_one, it)) for it in todo]:
            try:
                fut.result()
            except Exception:
                failed += 1
                log.error("failed: %s", a.filename, exc_info=True)
                continue
            chunks += store.estimate_chunks(a.markdown)
            if old:
                updated += 1
            else:
                added += 1

    # 4. Remove documents whose article disappeared upstream. Only safe on a full scrape,
    #    otherwise a --limit run would wipe everything that was not fetched.
    if not limit:
        for key, (doc_name, _) in remote.items():
            if key not in seen:
                store.delete(client, doc_name)
                removed += 1

    log.info("RESULT added=%d updated=%d skipped=%d removed=%d failed=%d files_uploaded=%d "
             "est_chunks_embedded=%d store=%s", added, updated, skipped, removed, failed,
             added + updated, chunks, st.name)
    # Non-zero exit marks the scheduled run as failed so it is visible in the job history.
    return 1 if failed else 0


def main() -> None:
    load_dotenv()  # local runs read .env; in Docker/CI the variables come from the environment
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    # The Gemini SDK logs every HTTP call at INFO, which drowns the job summary.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    p = argparse.ArgumentParser()
    p.add_argument("--limit", type=int, help="only process the first N articles")
    p.add_argument("--dry-run", action="store_true", help="scrape + write markdown, no upload")
    p.add_argument("--out", default=os.path.join(tempfile.gettempdir(), "articles"),
                   help="directory for the generated .md files")
    args = p.parse_args()
    sys.exit(run(args.limit, args.dry_run, Path(args.out)))


if __name__ == "__main__":
    main()
