"""get_rolling_returns: how consistent a fund has been, from every trailing N-year window."""
from __future__ import annotations

from fundsense.metrics.service import rolling_for_scheme
from fundsense.tools.formatting import display_row
from fundsense.tools.funds import resolve


def get_rolling_returns(funds: list[str | int], periods: list[int] | None = None) -> dict:
    periods = periods or [3]
    rows, unresolved = [], []
    for f in funds:
        sch = resolve(str(f))
        if not sch:
            unresolved.append(str(f))
            continue
        for p in periods:
            summary, _, _, bench = rolling_for_scheme(sch["scheme_code"], p)
            rows.append({"scheme_code": sch["scheme_code"], "scheme_name": sch["scheme_name"],
                         "category": sch["category"], "benchmark": bench, **summary.to_dict()})
    display = []
    for r in rows:
        d = display_row(r)
        d["insufficient_data"] = r["insufficient_data"]
        display.append(d)
    return {"tool": "get_rolling_returns", "rows": display, "raw_rows": rows, "unresolved": unresolved,
            "method": ("annualised return of every daily trailing window of window_years, from AMFI NAVs; "
                       "pct_beat_benchmark compares each window with the benchmark TRI over the same dates")}
