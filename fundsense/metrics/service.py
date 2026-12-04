"""Loads series from Postgres, runs the metrics engine, stores results."""
from __future__ import annotations

import logging

import pandas as pd

from fundsense.config import get_settings
from fundsense.db import connect, query_df
from fundsense.metrics import engine

log = logging.getLogger(__name__)
PERIODS = (1, 3, 5)


def load_nav(scheme_code: int, readonly: bool = True) -> pd.Series:
    df = query_df("SELECT nav_date, nav FROM nav_history WHERE scheme_code=%s ORDER BY nav_date",
                  (scheme_code,), readonly=readonly)
    if df.empty:
        return pd.Series(dtype="float64")
    return pd.Series(df["nav"].astype(float).to_numpy(), index=pd.to_datetime(df["nav_date"]))


def load_benchmark(index_name: str, readonly: bool = True) -> pd.Series:
    df = query_df("SELECT value_date, value FROM benchmark_history WHERE index_name=%s ORDER BY value_date",
                  (index_name,), readonly=readonly)
    if df.empty:
        return pd.Series(dtype="float64")
    return pd.Series(df["value"].astype(float).to_numpy(), index=pd.to_datetime(df["value_date"]))


def scheme_benchmark(scheme_code: int, readonly: bool = True) -> str | None:
    df = query_df("SELECT benchmark FROM schemes WHERE scheme_code=%s", (scheme_code,), readonly=readonly)
    return None if df.empty else df.iloc[0]["benchmark"]


def compute_for_scheme(scheme_code: int, years: int, benchmark: str | None = None,
                       readonly: bool = True) -> engine.MetricSet:
    rf = get_settings().risk_free_rate
    nav = load_nav(scheme_code, readonly)
    if nav.empty:
        return engine.MetricSet(years, None, None, risk_free_rate=rf, insufficient_data=True)
    bench_name = benchmark or scheme_benchmark(scheme_code, readonly)
    bench = load_benchmark(bench_name, readonly) if bench_name else None
    return engine.compute_all(nav, years, rf, bench)


def _series_for(scheme_code: int, benchmark: str | None, readonly: bool):
    nav = load_nav(scheme_code, readonly)
    bench_name = benchmark or scheme_benchmark(scheme_code, readonly)
    bench = load_benchmark(bench_name, readonly) if bench_name else None
    return nav, bench, bench_name


def rolling_for_scheme(scheme_code: int, years: int, benchmark: str | None = None,
                       readonly: bool = True) -> tuple[engine.RollingSummary, pd.Series, pd.Series | None, str | None]:
    """Summary plus the fund's and benchmark's rolling-return series."""
    nav, bench, bench_name = _series_for(scheme_code, benchmark, readonly)
    if nav.empty:
        return engine.RollingSummary(years, 0, None, None, insufficient_data=True), pd.Series(dtype="float64"), None, bench_name
    rb = engine.rolling_returns(bench, years) if bench is not None and len(bench) else None
    return engine.rolling_summary(nav, years, bench), engine.rolling_returns(nav, years), rb, bench_name


def sip_for_scheme(scheme_code: int, amount: float, start, end=None, day: int = 1,
                   readonly: bool = True) -> tuple[engine.SipResult, str | None]:
    nav, bench, bench_name = _series_for(scheme_code, None, readonly)
    return engine.sip_backtest(nav, amount, start, end, day, bench), bench_name


def refresh_fund_metrics() -> int:
    """Recompute fund_metrics for every scheme (run after each NAV refresh)."""
    rf = get_settings().risk_free_rate
    schemes = query_df("SELECT scheme_code, benchmark FROM schemes", readonly=False)
    bench_cache: dict[str, pd.Series] = {}
    n = 0
    with connect() as conn:
        for row in schemes.itertuples():
            nav = load_nav(row.scheme_code, readonly=False)
            if nav.empty:
                continue
            bench = None
            if row.benchmark:
                if row.benchmark not in bench_cache:
                    bench_cache[row.benchmark] = load_benchmark(row.benchmark, readonly=False)
                bench = bench_cache[row.benchmark]
            for years in PERIODS:
                m = engine.compute_all(nav, years, rf, bench)
                if m.insufficient_data:
                    conn.execute("DELETE FROM fund_metrics WHERE scheme_code=%s AND period_years=%s",
                                 (row.scheme_code, years))
                    continue
                conn.execute(
                    """INSERT INTO fund_metrics (scheme_code, period_years, as_of, cagr, volatility, sharpe,
                           sortino, max_drawdown, alpha, beta, tracking_error, benchmark_cagr,
                           outperformance, risk_free_rate, computed_at)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s, now())
                       ON CONFLICT (scheme_code, period_years) DO UPDATE SET
                           as_of=EXCLUDED.as_of, cagr=EXCLUDED.cagr, volatility=EXCLUDED.volatility,
                           sharpe=EXCLUDED.sharpe, sortino=EXCLUDED.sortino,
                           max_drawdown=EXCLUDED.max_drawdown, alpha=EXCLUDED.alpha, beta=EXCLUDED.beta,
                           tracking_error=EXCLUDED.tracking_error, benchmark_cagr=EXCLUDED.benchmark_cagr,
                           outperformance=EXCLUDED.outperformance, risk_free_rate=EXCLUDED.risk_free_rate,
                           computed_at=now()""",
                    (row.scheme_code, years, m.end_date, m.cagr, m.volatility, m.sharpe, m.sortino,
                     m.max_drawdown, m.alpha, m.beta, m.tracking_error, m.benchmark_cagr,
                     m.outperformance, rf),
                )
                n += 1
            for years in PERIODS:
                r = engine.rolling_summary(nav, years, bench)
                if r.insufficient_data:
                    conn.execute("DELETE FROM fund_rolling WHERE scheme_code=%s AND window_years=%s",
                                 (row.scheme_code, years))
                    continue
                conn.execute(
                    """INSERT INTO fund_rolling (scheme_code, window_years, as_of, observations, first_end_date,
                           min_return, median_return, mean_return, max_return, pct_positive, pct_beat_benchmark,
                           computed_at)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s, now())
                       ON CONFLICT (scheme_code, window_years) DO UPDATE SET
                           as_of=EXCLUDED.as_of, observations=EXCLUDED.observations,
                           first_end_date=EXCLUDED.first_end_date, min_return=EXCLUDED.min_return,
                           median_return=EXCLUDED.median_return, mean_return=EXCLUDED.mean_return,
                           max_return=EXCLUDED.max_return, pct_positive=EXCLUDED.pct_positive,
                           pct_beat_benchmark=EXCLUDED.pct_beat_benchmark, computed_at=now()""",
                    (row.scheme_code, years, r.last_end_date, r.observations, r.first_end_date, r.min_return,
                     r.median_return, r.mean_return, r.max_return, r.pct_positive, r.pct_beat_benchmark),
                )
        conn.commit()
    log.info("fund_metrics refreshed: %d rows", n)
    return n


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print(refresh_fund_metrics())
