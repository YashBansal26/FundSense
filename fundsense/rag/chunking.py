"""PDF -> page-aware chunks. Every chunk keeps its 1-based page number."""
from __future__ import annotations

import re
from dataclasses import dataclass

CHUNK_CHARS = 1000
OVERLAP_CHARS = 150

# Section headings commonly used in SEBI-format SIDs and KIMs.
SECTION_PATTERNS = [
    "investment objective", "asset allocation", "investment strateg", "risk factors", "risk mitigation",
    "fund manager", "benchmark", "load structure", "exit load", "scheme specific risk",
    "who can invest", "highlights", "minimum application", "dividend policy", "riskometer",
]
HEADING_RE = re.compile(r"^\s*(?:[IVX]+\.|\d+(?:\.\d+)*\.?|[A-H]\.)?\s*([A-Z][A-Za-z &/,'()-]{3,80})\s*:?\s*$")


@dataclass
class Chunk:
    page: int
    section: str | None
    text: str


def detect_section(line: str, current: str | None) -> str | None:
    low = line.strip().lower()
    if len(low) > 90:
        return current
    for p in SECTION_PATTERNS:
        if low.lstrip("0123456789.ivx) ").startswith(p):
            return line.strip().rstrip(":")
    if HEADING_RE.match(line) and line.strip().isupper() and len(line.split()) <= 10:
        return line.strip().rstrip(":").title()
    return current


def split_text(text: str, size: int = CHUNK_CHARS, overlap: int = OVERLAP_CHARS) -> list[str]:
    text = re.sub(r"[ \t]+", " ", text).strip()
    if len(text) <= size:
        return [text] if text else []
    out, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):  # break at a sentence or line boundary if possible
            cut = max(text.rfind(". ", start, end), text.rfind("\n", start, end))
            if cut > start + size // 2:
                end = cut + 1
        out.append(text[start:end].strip())
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return [c for c in out if c]


def chunk_pages(pages: list[str]) -> list[Chunk]:
    """``pages[i]`` is the text of page i+1."""
    chunks: list[Chunk] = []
    section = None
    for i, page_text in enumerate(pages, start=1):
        buf: list[str] = []
        buf_section = section
        for line in page_text.splitlines():
            new_section = detect_section(line, section)
            if new_section != section and buf:
                chunks += [Chunk(i, buf_section, t) for t in split_text("\n".join(buf))]
                buf = []
            if new_section != section:
                section, buf_section = new_section, new_section
            buf.append(line)
        if buf:
            chunks += [Chunk(i, buf_section, t) for t in split_text("\n".join(buf))]
    return [c for c in chunks if len(c.text) >= 40]


def pdf_pages(path: str) -> list[str]:
    import fitz  # PyMuPDF
    with fitz.open(path) as doc:
        return [page.get_text("text") for page in doc]
