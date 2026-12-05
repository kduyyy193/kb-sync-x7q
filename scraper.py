"""Fetch Help Center articles from the Zendesk API and normalize them to Markdown."""
import hashlib
import re
from dataclasses import dataclass

import requests
from bs4 import BeautifulSoup
from markdownify import MarkdownConverter

BASE = "https://support.optisigns.com"
API = f"{BASE}/api/v2/help_center/en-us/articles.json"

# Elements that never belong in the article body.
JUNK_SELECTORS = ["script", "style", "nav", "aside", "footer", "iframe", "noscript",
                  ".article-votes", ".article-relatives", ".share", ".breadcrumbs"]


@dataclass
class Article:
    id: int
    slug: str
    title: str
    url: str
    updated_at: str
    markdown: str

    @property
    def filename(self) -> str:
        return f"{self.slug}.md"

    @property
    def content_hash(self) -> str:
        # Hash of the final Markdown (not the raw HTML), so cosmetic HTML churn that
        # normalizes to identical Markdown does not trigger a re-upload.
        return hashlib.sha256(self.markdown.encode("utf-8")).hexdigest()


class _Converter(MarkdownConverter):
    """ATX headings, fenced code blocks (keeps the language when Zendesk provides one)."""

    def convert_pre(self, el, text, parent_tags=None, **kwargs):
        # Use get_text() so code is emitted verbatim instead of being re-escaped as Markdown.
        code = el.get_text()
        lang = ""
        inner = el.find("code")
        for cls in (inner.get("class") if inner else None) or el.get("class") or []:
            if cls.startswith("language-"):
                lang = cls[len("language-"):]
        return f"\n\n```{lang}\n{code.strip(chr(10))}\n```\n\n"


def html_to_markdown(html: str) -> str:
    soup = BeautifulSoup(html or "", "html.parser")
    for sel in JUNK_SELECTORS:
        for node in soup.select(sel):
            node.decompose()
    # Drop empty anchors / images without a source.
    for img in soup.find_all("img"):
        if not img.get("src"):
            img.decompose()
    md = _Converter(heading_style="ATX", bullets="-", escape_underscores=False).convert_soup(soup)
    md = re.sub(r"\n{3,}", "\n\n", md)
    return md.strip()


def slugify(url: str, article_id: int) -> str:
    # html_url looks like .../articles/123456-How-to-add-a-YouTube-video
    tail = url.rstrip("/").rsplit("/", 1)[-1]
    tail = re.sub(r"^\d+-?", "", tail).lower()
    tail = re.sub(r"[^a-z0-9]+", "-", tail).strip("-")
    return f"{tail}-{article_id}" if tail else str(article_id)


def fetch_articles(limit: int | None = None) -> list[Article]:
    out: list[Article] = []
    url = f"{API}?per_page=100"  # 100 is the Zendesk maximum page size
    session = requests.Session()
    while url:  # follow next_page until the API says there are no more pages
        resp = session.get(url, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        for a in data["articles"]:
            if a.get("draft") or not a.get("body"):
                continue
            body = html_to_markdown(a["body"])
            if not body:
                continue
            # Title + "Article URL:" header give the assistant something to cite per document.
            md = (f"# {a['title'].strip()}\n\n"
                  f"Article URL: {a['html_url']}\n\n"
                  f"{body}\n")
            out.append(Article(a["id"], slugify(a["html_url"], a["id"]), a["title"].strip(),
                               a["html_url"], a["updated_at"], md))
            if limit and len(out) >= limit:
                return out
        url = data.get("next_page")
    return out
