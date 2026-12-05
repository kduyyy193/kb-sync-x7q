"""Gemini File Search store helpers: find/create the store, list docs, upload, delete."""
import math
import time

from google import genai
from google.genai import types

MAX_TOKENS_PER_CHUNK = 400
MAX_OVERLAP_TOKENS = 50


def estimate_chunks(text: str) -> int:
    """Gemini does not report chunk counts, so mirror its whitespace chunker locally."""
    words = len(text.split())
    step = MAX_TOKENS_PER_CHUNK - MAX_OVERLAP_TOKENS
    return max(1, math.ceil(max(words - MAX_OVERLAP_TOKENS, 1) / step))


def get_or_create_store(client: genai.Client, display_name: str) -> types.FileSearchStore:
    for s in client.file_search_stores.list():
        if s.display_name == display_name:
            return s
    return client.file_search_stores.create(config={"display_name": display_name})


def remote_index(client: genai.Client, store_name: str) -> dict[str, tuple[str, str]]:
    """article_id -> (document resource name, content hash). The store is the source of truth,
    so the job needs no local state and survives ephemeral containers."""
    index = {}
    for doc in client.file_search_stores.documents.list(parent=store_name):
        meta = {m.key: m.string_value for m in (doc.custom_metadata or [])}
        if "article_id" in meta:
            index[meta["article_id"]] = (doc.name, meta.get("hash", ""))
    return index


def upload(client: genai.Client, store_name: str, path: str, display_name: str,
           article_id: int, content_hash: str) -> None:
    op = client.file_search_stores.upload_to_file_search_store(
        file=path,
        file_search_store_name=store_name,
        config={
            "display_name": display_name,
            "mime_type": "text/markdown",
            "custom_metadata": [
                {"key": "article_id", "string_value": str(article_id)},
                {"key": "hash", "string_value": content_hash},
            ],
            "chunking_config": {"white_space_config": {
                "max_tokens_per_chunk": MAX_TOKENS_PER_CHUNK,
                "max_overlap_tokens": MAX_OVERLAP_TOKENS}},
        },
    )
    while not op.done:
        time.sleep(2)
        op = client.operations.get(op)
    if op.error:
        raise RuntimeError(f"upload failed for {display_name}: {op.error}")


def delete(client: genai.Client, doc_name: str) -> None:
    client.file_search_stores.documents.delete(name=doc_name, config={"force": True})
