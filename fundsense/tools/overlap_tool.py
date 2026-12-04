"""get_overlap: common stocks and portfolio overlap between funds, from the AMCs' monthly disclosures."""
from __future__ import annotations

from itertools import combinations

from fundsense.holdings import holdings, overlap
from fundsense.tools.funds import resolve

TOP_COMMON = 10


def _pct(x: float) -> str:
    return f"{x:.2f}%"


def get_overlap(funds: list[str | int]) -> dict:
    resolved, unresolved = [], []
    for f in funds:
        sch = resolve(str(f))
        if sch and sch["scheme_code"] not in [s["scheme_code"] for s in resolved]:
            resolved.append(sch)
        elif not sch:
            unresolved.append(str(f))
    data = holdings([s["scheme_code"] for s in resolved])
    no_data = [s["scheme_name"] for s in resolved if s["scheme_code"] not in data]
    have = [s for s in resolved if s["scheme_code"] in data]
    rows, raw, common_rows = [], [], []
    for a, b in combinations(have, 2):
        da, db = data[a["scheme_code"]], data[b["scheme_code"]]
        ov = overlap(da["positions"], db["positions"])
        raw.append({"fund_a": a["scheme_name"], "fund_b": b["scheme_name"], **{k: v for k, v in ov.items() if k != "common"}})
        rows.append({"fund_a": a["scheme_name"], "fund_b": b["scheme_name"], "overlap": _pct(ov["overlap_pct"]),
                     "common_stocks": ov["common_count"], "stocks_a": ov["count_a"], "stocks_b": ov["count_b"],
                     "as_of_a": str(da["as_of"]), "as_of_b": str(db["as_of"])})
        for c in ov["common"][:TOP_COMMON]:
            common_rows.append({"fund_a": a["scheme_name"], "fund_b": b["scheme_name"], "stock": c["instrument"],
                                "weight_a": _pct(c["weight_a"]), "weight_b": _pct(c["weight_b"])})
    top = []
    if len(have) == 1:          # one fund: show its biggest holdings instead
        d = data[have[0]["scheme_code"]]
        top = [{"scheme_name": have[0]["scheme_name"], "stock": p.instrument, "industry": p.industry,
                "weight": _pct(p.weight), "as_of": str(d["as_of"])} for p in list(d["positions"].values())[:TOP_COMMON]]
    return {"tool": "get_overlap", "rows": rows, "common_stocks": common_rows, "top_holdings": top, "raw_rows": raw,
            "unresolved": unresolved, "no_holdings_data": no_data,
            "method": ("from each AMC's latest monthly portfolio disclosure (SEBI-mandated Excel files); overlap is the "
                       "sum over common ISINs of the smaller of the two weights, as % of net assets")}
