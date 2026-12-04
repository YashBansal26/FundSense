"""Independent ground-truth calculations for the benchmark.

Deliberately written separately from fundsense.metrics (plain NumPy, own SQL,
own windowing) so the benchmark does not grade FundSense with its own code.
"""
from __future__ import annotations

import math
from datetime import date

import numpy as np
import psycopg

from fundsense.config import get_settings


def _conn():
    return psycopg.connect(get_settings().database_url)


def series(table: str, key_col: str, key, date_col: str, val_col: str) -> tuple[list[date], np.ndarray]:
    with _conn() as c:
        rows = c.execute(f"SELECT {date_col}, {val_col} FROM {table} WHERE {key_col}=%s ORDER BY {date_col}",
                         (key,)).fetchall()
    return [r[0] for r in rows], np.array([float(r[1]) for r in rows])


def nav(code: int):
    return series("nav_history", "scheme_code", code, "nav_date", "nav")


def index(name: str):
    return series("benchmark_history", "index_name", name, "value_date", "value")


def window(dates: list[date], vals: np.ndarray, years: int):
    if not dates:
        return None
    end = dates[-1]
    try:
        target = end.replace(year=end.year - years)
    except ValueError:  # 29 Feb
        target = end.replace(year=end.year - years, day=28)
    if (dates[0] - target).days > 7:
        return None
    i = 0
    for j, d in enumerate(dates):
        if d <= target:
            i = j
    return dates[i:], vals[i:]


def cagr(dates, vals):
    days = (dates[-1] - dates[0]).days
    return (vals[-1] / vals[0]) ** (365.25 / days) - 1


def max_drawdown(vals):
    peak, worst = vals[0], 0.0
    for v in vals:
        peak = max(peak, v)
        worst = min(worst, v / peak - 1)
    return worst


def sharpe(vals, rf):
    r = vals[1:] / vals[:-1] - 1
    rfd = (1 + rf) ** (1 / 252) - 1
    ex = r - rfd
    return ex.mean() / ex.std(ddof=1) * math.sqrt(252)


def volatility(vals):
    r = vals[1:] / vals[:-1] - 1
    return r.std(ddof=1) * math.sqrt(252)


def fund_truth(code: int, years: int, bench: str | None) -> dict | None:
    rf = get_settings().risk_free_rate
    d, v = nav(code)
    w = window(d, v, years)
    if w is None:
        return None
    wd, wv = w
    out = {"cagr": cagr(wd, wv), "max_drawdown": max_drawdown(wv), "sharpe": sharpe(wv, rf),
           "volatility": volatility(wv)}
    if bench:
        bd, bv = index(bench)
        sel = [(x, y) for x, y in zip(bd, bv) if wd[0] <= x <= wd[-1]]
        if len(sel) > 1 and (sel[0][0] - wd[0]).days <= 7:
            bdd, bvv = zip(*sel)
            out["benchmark_cagr"] = cagr(list(bdd), np.array(bvv))
            out["outperformance"] = out["cagr"] - out["benchmark_cagr"]
    return out
