"""get_metrics: exact metrics from NAV data, computed in Python."""
from __future__ import annotations

from fundsense.config import get_settings
from fundsense.metrics.service import compute_for_scheme
from fundsense.tools.formatting import display_row
from fundsense.tools.funds import resolve


def get_metrics(funds: list[str | int], periods: list[int] | None = None, benchmark: str | None = None) -> dict:
    periods = periods or [3]
    s = get_settings()
    results, unresolved = [], []
    for f in funds:
        sch = resolve(str(f))
        if not sch:
            unresolved.append(str(f))
            continue
        for p in periods:
            m = compute_for_scheme(sch["scheme_code"], p, benchmark).to_dict()
            row = {"scheme_code": sch["scheme_code"], "scheme_name": sch["scheme_name"],
                   "category": sch["category"], "benchmark": benchmark or sch["benchmark"], **m}
            results.append(row)
    display = []
    for r in results:
        d = display_row(r)
        d["insufficient_data"] = r["insufficient_data"]
        display.append(d)
    return {"tool": "get_metrics", "rows": display, "raw_rows": results, "unresolved": unresolved,
            "risk_free_rate": f"{s.risk_free_rate * 100:.2f}%", "risk_free_rate_source": s.risk_free_rate_source,
            "method": "daily NAV returns; 252 trading days; CAGR on calendar days; benchmark = Nifty TRI"}
