"""Downloads SID/KIM PDFs listed in data/documents.yaml, chunks them per page,
embeds the chunks and stores them in pgvector."""
from __future__ import annotations

import argparse
import hashlib
import logging
from pathlib import Path

import yaml

from fundsense.db import connect, log_ingestion
from fundsense.ingest.http import client, request_with_retry
from fundsense.rag.chunking import chunk_pages, pdf_pages
from fundsense.rag.embed import embed_passages

log = logging.getLogger(__name__)
MANIFEST = Path("data/documents.yaml")
PDF_DIR = Path("data/pdfs")


def load_manifest() -> list[dict]:
    return (yaml.safe_load(MANIFEST.read_text(encoding="utf-8")) or {}).get("documents") or []


def local_path(entry: dict) -> Path:
    return PDF_DIR / (entry.get("file") or f"{entry['scheme_code']}_{entry['doc_type']}.pdf")


def download(entries: list[dict]) -> None:
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    with client(timeout=180) as c:
        for e in entries:
            p = local_path(e)
            if p.exists():
                continue
            try:
                r = request_with_retry(c, "GET", e["url"])
                if not r.content.startswith(b"%PDF"):
                    raise ValueError("response is not a PDF")
                p.write_bytes(r.content)
                log.info("downloaded %s", p)
            except Exception as ex:
                log.error("could not download %s: %s", e["url"], ex)


def ingest_one(conn, entry: dict) -> int:
    p = local_path(entry)
    if not p.exists():
        log.warning("missing %s, skipping", p)
        return 0
    sha = hashlib.sha256(p.read_bytes()).hexdigest()
    if conn.execute("SELECT 1 FROM documents WHERE file_sha256=%s", (sha,)).fetchone():
        return 0
    # replace an older version of the same fund/doc type
    conn.execute("DELETE FROM documents WHERE scheme_code IS NOT DISTINCT FROM %s AND doc_type=%s",
                 (entry.get("scheme_code"), entry["doc_type"]))
    doc_id = conn.execute(
        """INSERT INTO documents (scheme_code, fund_name, doc_type, source_url, doc_date, file_sha256)
           VALUES (%s,%s,%s,%s,%s,%s) RETURNING document_id""",
        (entry.get("scheme_code"), entry["fund_name"], entry["doc_type"], entry["url"],
         entry.get("doc_date"), sha),
    ).fetchone()["document_id"]
    chunks = chunk_pages(pdf_pages(str(p)))
    vecs = embed_passages([c.text for c in chunks])
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO chunks (document_id, page, section, text, embedding) VALUES (%s,%s,%s,%s,%s::vector)",
            [(doc_id, c.page, c.section, c.text, str(v)) for c, v in zip(chunks, vecs)],
        )
    log_ingestion(conn, "documents", "ok", len(chunks), entry["url"], entry["fund_name"])
    log.info("%s %s: %d chunks", entry["fund_name"], entry["doc_type"], len(chunks))
    return len(chunks)


def run(do_download: bool = False) -> int:
    entries = load_manifest()
    if do_download:
        download(entries)
    total = 0
    with connect() as conn:
        for e in entries:
            total += ingest_one(conn, e)
            conn.commit()
    return total


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    ap = argparse.ArgumentParser()
    ap.add_argument("--download", action="store_true")
    run(ap.parse_args().download)
