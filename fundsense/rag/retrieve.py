"""Vector search over SID/KIM chunks in pgvector, with page citations."""
from __future__ import annotations

from dataclasses import asdict, dataclass

from fundsense.db import connect_ro
from fundsense.rag.embed import embed_query
from fundsense.rag.injection import is_suspicious, redact_db_only_numbers


@dataclass
class Passage:
    chunk_id: int
    document_id: int
    fund_name: str
    scheme_code: int | None
    doc_type: str
    source_url: str
    page: int
    section: str | None
    text: str
    score: float

    @property
    def citation(self) -> str:
        return f"{self.fund_name} {self.doc_type}, p.{self.page}"

    def to_dict(self) -> dict:
        d = asdict(self)
        d["citation"] = self.citation
        return d


def search(query: str, k: int = 5, scheme_codes: list[int] | None = None,
           doc_type: str | None = None, fetch_k: int = 20) -> tuple[list[Passage], int]:
    """Returns (passages, number_dropped_for_injection)."""
    vec = embed_query(query)
    where, params = [], [str(vec)]
    if scheme_codes:
        where.append("d.scheme_code = ANY(%s)")
        params.append(scheme_codes)
    if doc_type:
        where.append("d.doc_type = %s")
        params.append(doc_type)
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    sql = f"""
        SELECT c.chunk_id, c.document_id, d.fund_name, d.scheme_code, d.doc_type, d.source_url,
               c.page, c.section, c.text, 1 - (c.embedding <=> %s::vector) AS score
        FROM chunks c JOIN documents d USING (document_id)
        {clause}
        ORDER BY score DESC LIMIT {int(fetch_k)}"""
    # first %s is the vector used in the SELECT list
    with connect_ro() as conn:
        rows = conn.execute(sql, params).fetchall()
    out, dropped = [], 0
    for r in rows:
        if is_suspicious(r["text"]):
            dropped += 1
            continue
        r = dict(r)
        r["text"] = redact_db_only_numbers(r["text"])
        out.append(Passage(**r))
        if len(out) >= k:
            break
    return out, dropped
