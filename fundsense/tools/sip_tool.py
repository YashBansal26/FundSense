"""sip_backtest: what a monthly SIP would have grown to, on real NAVs, with XIRR."""
from __future__ import annotations

from datetime import date

from fundsense.metrics.service import sip_for_scheme
from fundsense.tools.formatting import display_row
from fundsense.tools.funds import resolve

DEFAULT_AMOUNT = 5000


def run_sip(funds: list[str | int], amount: float | None = None, start_date: str | None = None,
            end_date: str | None = None, day: int = 1) -> dict:
    amount = float(amount or DEFAULT_AMOUNT)
    start_date = start_date or f"{date.today().year - 5}-01-01"
    rows, unresolved = [], []
    for f in funds:
        sch = resolve(str(f))
        if not sch:
            unresolved.append(str(f))
            continue
        res, bench = sip_for_scheme(sch["scheme_code"], amount, start_date, end_date, day)
        d = res.to_dict()
        d.pop("schedule", None)
        rows.append({"scheme_code": sch["scheme_code"], "scheme_name": sch["scheme_name"], "benchmark": bench, **d})
    display = []
    for r in rows:
        d = display_row(r)
        d["insufficient_data"] = r["insufficient_data"]
        d["start_adjusted"] = r["start_adjusted"]
        display.append(d)
    return {"tool": "sip_backtest", "rows": display, "raw_rows": rows, "unresolved": unresolved,
            "method": ("monthly installment on day_of_month, bought at that day's NAV or the next available NAV; "
                       "no stamp duty, loads or taxes; benchmark gets the same cash flows into its TRI; "
                       "XIRR on a 365-day year; start_adjusted means the NAV history begins after the requested start")}
