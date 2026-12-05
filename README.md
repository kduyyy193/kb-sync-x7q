# kb-sync

Scrapes the support Help Center, converts articles to Markdown and keeps a Gemini File Search store in sync. Runs once a day and uploads only what changed.

## Setup
```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.sample .env        # then put your GEMINI_API_KEY in .env
```

## Run locally
```bash
python main.py --dry-run --limit 5   # scrape + write Markdown only, no upload
python main.py                       # full run: scrape, diff, upload delta
python ask.py "How do I add a YouTube video?"   # sanity check with citations
```
Docker: `docker build -t kb-sync . && docker run --rm -e GEMINI_API_KEY=... kb-sync` (runs once, exits 0).

## How it works
- **Scrape**: Zendesk Help Center API (`/api/v2/help_center/en-us/articles.json`), drafts skipped. HTML is cleaned (nav, scripts, votes removed) and converted to Markdown with ATX headings, fenced code blocks and links kept. Each file starts with `# Title` and an `Article URL:` line so the assistant can cite it. Files are named `<slug>-<id>.md`.
- **Upload**: Gemini File Search API, via script only.
- **Chunking**: whitespace chunker, 400 tokens per chunk with 50 overlap. Articles are short and structured, so ~400 tokens keeps a heading and its steps together, and the overlap avoids cutting a step in half. Gemini does not report chunk counts, so the log shows an *estimate* computed with the same parameters.
- **Delta detection**: each uploaded document carries `article_id` and a SHA-256 `hash` of its Markdown as custom metadata. Each run lists the store, then: new id = **added**, hash changed = **updated** (old document deleted, new one uploaded), same hash = **skipped**. Articles gone from the source are removed. The store is the source of truth, so the container needs no persistent state.
- Log line: `RESULT added=… updated=… skipped=… removed=… failed=… files_uploaded=… est_chunks_embedded=…`

## Assistant
Created in Google AI Studio with the required system prompt and the File Search store attached.

## Daily job
Not deployed. `.github/workflows/daily.yml` is ready to build the Docker image and run it every day at 02:00 UTC, but the GitHub account hosting this repo has Actions blocked by a billing lock, so no scheduled run exists yet. The image itself is the deployable unit (`docker run -e GEMINI_API_KEY=... kb-sync` runs once and exits).

Last full run (local), the delta check on the second run: `added=1 updated=0 skipped=397 removed=0 failed=0`. The first run uploaded 392 files (~1,100 estimated chunks).

## Sample answer
`<ADD SCREENSHOT: "How do I add a YouTube video?" with cited Article URLs>`
