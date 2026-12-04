"""search_docs: retrieval over SID/KIM chunks with page citations."""
from __future__ import annotations

from fundsense.rag.retrieve import search
from fundsense.tools.funds import resolve


def search_docs(query: str, funds: list[str] | None = None, k: int = 5) -> dict:
    codes, unresolved = [], []
    for f in funds or []:
        s = resolve(f)
        (codes.append(s["scheme_code"]) if s else unresolved.append(f))
    passages, dropped = search(query, k=k, scheme_codes=codes or None)
    return {"tool": "search_docs", "query": query, "passages": [p.to_dict() for p in passages],
            "dropped_for_injection": dropped, "unresolved": unresolved}
