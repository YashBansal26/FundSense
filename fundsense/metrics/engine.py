"""Risk and return metrics, computed in Python from NAV / index series.

All functions are pure: they take pandas Series indexed by date and return
floats (decimals, so 0.12 means 12%) or ``None`` when there is not enough data.
The LLM never computes any of these numbers.

Conventions
-----------
* Daily simple returns from consecutive observations (no forward filling).
* 252 trading days per year for annualising volatility-type figures.
* CAGR uses calendar days: (end/start) ** (365.25 / days) - 1.
* A trailing window of N years starts at the last observation on or before
  ``end - N years``. If the series starts later than that (plus a small
  tolerance), the window is reported as insufficient data (``None``).
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

TRADING_DAYS = 252
DAYS_PER_YEAR = 365.25
START_TOLERANCE_DAYS = 7      # allow for holidays around the window start
MIN_OBSERVATIONS = 20         # minimum returns needed for risk statistics


def _clean(series: pd.Series) -> pd.Series:
    s = pd.Series(series, dtype="float64").dropna()
    s.index = pd.to_datetime(s.index)
    s = s[~s.index.duplicated(keep="last")].sort_index()
    if (s <= 0).any():
        raise ValueError("NAV / index values must be positive")
    return s


def trailing_window(series: pd.Series, years: float, end: pd.Timestamp | None = None) -> pd.Series | None:
    """Slice of ``series`` covering the trailing ``years`` ending at ``end``."""
    s = _clean(series)
    if s.empty:
        return None
    end = pd.Timestamp(end) if end is not None else s.index[-1]
    s = s[s.index <= end]
    if s.empty:
        return None
    target_start = end - pd.DateOffset(years=int(years)) if float(years).is_integer() \
        else end - pd.Timedelta(days=years * DAYS_PER_YEAR)
    if s.index[0] > target_start + pd.Timedelta(days=START_TOLERANCE_DAYS):
        return None  # history too short
    before = s[s.index <= target_start]
    start = before.index[-1] if not before.empty else s.index[0]
    return s[s.index >= start]


def cagr(series: pd.Series) -> float | None:
    s = _clean(series)
    if len(s) < 2:
        return None
    days = (s.index[-1] - s.index[0]).days
    if days <= 0:
        return None
    return float((s.iloc[-1] / s.iloc[0]) ** (DAYS_PER_YEAR / days) - 1)


def daily_returns(series: pd.Series) -> pd.Series:
    return _clean(series).pct_change().dropna()


def volatility(series: pd.Series) -> float | None:
    r = daily_returns(series)
    if len(r) < MIN_OBSERVATIONS:
        return None
    return float(r.std(ddof=1) * math.sqrt(TRADING_DAYS))


def _daily_rf(rf_annual: float) -> float:
    return (1 + rf_annual) ** (1 / TRADING_DAYS) - 1


def sharpe(series: pd.Series, rf_annual: float) -> float | None:
    r = daily_returns(series)
    if len(r) < MIN_OBSERVATIONS:
        return None
    excess = r - _daily_rf(rf_annual)
    sd = excess.std(ddof=1)
    if np.isnan(sd) or sd < 1e-12:
        return None
    return float(excess.mean() / sd * math.sqrt(TRADING_DAYS))


def sortino(series: pd.Series, rf_annual: float) -> float | None:
    r = daily_returns(series)
    if len(r) < MIN_OBSERVATIONS:
        return None
    excess = r - _daily_rf(rf_annual)
    downside = np.minimum(excess.to_numpy(), 0.0)
    dd = math.sqrt(np.mean(downside ** 2))
    if dd < 1e-12:
        return None
    return float(excess.mean() / dd * math.sqrt(TRADING_DAYS))


def max_drawdown(series: pd.Series) -> float | None:
    s = _clean(series)
    if len(s) < 2:
        return None
    return float((s / s.cummax() - 1).min())


def _aligned_returns(fund: pd.Series, bench: pd.Series) -> pd.DataFrame:
    """Returns computed on the dates both series share."""
    df = pd.concat({"f": _clean(fund), "b": _clean(bench)}, axis=1, join="inner")
    return df.pct_change().dropna()


def beta(fund: pd.Series, bench: pd.Series) -> float | None:
    df = _aligned_returns(fund, bench)
    if len(df) < MIN_OBSERVATIONS:
        return None
    var_b = df["b"].var(ddof=1)
    if var_b < 1e-18:
        return None
    return float(df["f"].cov(df["b"], ddof=1) / var_b)


def alpha(fund: pd.Series, bench: pd.Series, rf_annual: float) -> float | None:
    """Annualised Jensen's alpha from daily returns."""
    df = _aligned_returns(fund, bench)
    if len(df) < MIN_OBSERVATIONS:
        return None
    b = beta(fund, bench)
    if b is None:
        return None
    rf = _daily_rf(rf_annual)
    daily_alpha = (df["f"].mean() - rf) - b * (df["b"].mean() - rf)
    return float(daily_alpha * TRADING_DAYS)


def tracking_error(fund: pd.Series, bench: pd.Series) -> float | None:
    df = _aligned_returns(fund, bench)
    if len(df) < MIN_OBSERVATIONS:
        return None
    return float((df["f"] - df["b"]).std(ddof=1) * math.sqrt(TRADING_DAYS))


@dataclass
class MetricSet:
    period_years: int
    start_date: str | None
    end_date: str | None
    cagr: float | None = None
    volatility: float | None = None
    sharpe: float | None = None
    sortino: float | None = None
    max_drawdown: float | None = None
    alpha: float | None = None
    beta: float | None = None
    tracking_error: float | None = None
    benchmark_cagr: float | None = None
    outperformance: float | None = None
    risk_free_rate: float | None = None
    insufficient_data: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


def compute_all(nav: pd.Series, years: int, rf_annual: float,
                bench: pd.Series | None = None, end: pd.Timestamp | None = None) -> MetricSet:
    """Every metric for one fund over one trailing window."""
    window = trailing_window(nav, years, end)
    if window is None or len(window) < 2:
        return MetricSet(years, None, None, risk_free_rate=rf_annual, insufficient_data=True)
    m = MetricSet(
        period_years=years,
        start_date=window.index[0].date().isoformat(),
        end_date=window.index[-1].date().isoformat(),
        cagr=cagr(window),
        volatility=volatility(window),
        sharpe=sharpe(window, rf_annual),
        sortino=sortino(window, rf_annual),
        max_drawdown=max_drawdown(window),
        risk_free_rate=rf_annual,
    )
    if bench is not None and len(bench):
        b = _clean(bench)
        b_window = b[(b.index >= window.index[0]) & (b.index <= window.index[-1])]
        # benchmark must cover the same window to be comparable
        if len(b_window) >= 2 and (b_window.index[0] - window.index[0]).days <= START_TOLERANCE_DAYS:
            m.benchmark_cagr = cagr(b_window)
            m.beta = beta(window, b_window)
            m.alpha = alpha(window, b_window, rf_annual)
            m.tracking_error = tracking_error(window, b_window)
            if m.cagr is not None and m.benchmark_cagr is not None:
                m.outperformance = m.cagr - m.benchmark_cagr
    return m
