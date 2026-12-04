"""Stock-level holdings from the AMCs' monthly portfolio disclosures, and the overlap between funds.

Overlap of two funds = the sum over common ISINs of the smaller of the two weights. It is the share of
each portfolio that is invested identically, 0% for no common stock and 100% for identical portfolios.
"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations

from fundsense.db import connect


@dataclass
class Position:
    isin: str
    instrument: str
    industry: str | None
    weight: float      # percent of net assets


def overlap(a: dict[str, Position], b: dict[str, Position]) -> dict:
    """Overlap between two portfolios keyed by ISIN."""
    common = sorted(set(a) & set(b), key=lambda i: -min(a[i].weight, b[i].weight))
    rows = [{"isin": i, "instrument": a[i].instrument or b[i].instrument, "industry": a[i].industry or b[i].industry,
             "weight_a": a[i].weight, "weight_b": b[i].weight, "overlap": min(a[i].weight, b[i].weight)}
            for i in common]
    return {"overlap_pct": sum(r["overlap"] for r in rows), "common_count": len(rows),
            "count_a": len(a), "count_b": len(b),
            "common_weight_a": sum(r["weight_a"] for r in rows), "common_weight_b": sum(r["weight_b"] for r in rows),
            "common": rows}


def holdings(codes: list[int]) -> dict[int, dict]:
    """Latest disclosed portfolio for each scheme: {code: {"as_of", "source_url", "positions": {isin: Position}}}."""
    if not codes:
        return {}
    with connect() as conn:
        rows = conn.execute(
            """SELECT scheme_code, as_of, isin, instrument, industry, weight, source_url
               FROM latest_holdings WHERE scheme_code = ANY(%s) ORDER BY weight DESC""", (list(codes),)).fetchall()
    out: dict[int, dict] = {}
    for r in rows:
        d = out.setdefault(r["scheme_code"], {"as_of": r["as_of"], "source_url": r["source_url"], "positions": {}})
        d["positions"][r["isin"]] = Position(r["isin"], r["instrument"], r["industry"], float(r["weight"]))
    return out


def coverage() -> list[dict]:
    """Which schemes have a disclosed portfolio loaded, and for which month."""
    with connect() as conn:
        return conn.execute(
            """SELECT s.scheme_code, s.scheme_name, s.amc, s.category, h.as_of, h.n
               FROM schemes s LEFT JOIN (SELECT scheme_code, max(as_of) AS as_of, count(*) AS n
                                         FROM latest_holdings GROUP BY scheme_code) h USING (scheme_code)
               ORDER BY s.amc, s.scheme_name""").fetchall()


def pairwise(codes: list[int]) -> list[tuple[int, int, dict]]:
    data = holdings(codes)
    return [(a, b, overlap(data[a]["positions"], data[b]["positions"]))
            for a, b in combinations([c for c in codes if c in data], 2)]
