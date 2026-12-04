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


# ---------------------------------------------------------------- rolling returns
def rolling_returns(series: pd.Series, years: int) -> pd.Series:
    """Annualised return of every trailing ``years`` window, indexed by the window's end date.

    Each window starts at the last observation on or before ``end - years``. Windows whose start
    would fall before the series begins (beyond the tolerance) are skipped, as are windows where the
    nearest earlier observation is more than ``START_TOLERANCE_DAYS`` away from the target start.
    """
    s = _clean(series)
    if len(s) < 2:
        return pd.Series(dtype="float64")
    idx = s.index
    targets = pd.DatetimeIndex([t - pd.DateOffset(years=int(years)) for t in idx])
    pos = idx.searchsorted(targets, side="right") - 1
    ok = (pos >= 0)
    pos_c = np.where(ok, pos, 0)
    start_dates = idx[pos_c]
    ok &= (targets - start_dates) <= pd.Timedelta(days=START_TOLERANCE_DAYS)
    days = (idx - start_dates).days.to_numpy()
    ok &= days > 0
    vals = s.to_numpy()
    with np.errstate(divide="ignore", invalid="ignore"):
        ret = (vals / vals[pos_c]) ** (DAYS_PER_YEAR / np.where(days > 0, days, 1)) - 1
    return pd.Series(ret[ok], index=idx[ok])


@dataclass
class RollingSummary:
    window_years: int
    observations: int
    first_end_date: str | None
    last_end_date: str | None
    min_return: float | None = None
    median_return: float | None = None
    mean_return: float | None = None
    max_return: float | None = None
    pct_positive: float | None = None
    pct_beat_benchmark: float | None = None
    benchmark_observations: int = 0
    insufficient_data: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


MIN_ROLLING_OBS = 20


def rolling_summary(nav: pd.Series, years: int, bench: pd.Series | None = None) -> RollingSummary:
    """Distribution of rolling ``years`` returns, and how often the fund beat its benchmark's rolling return
    over the same window (compared on end dates both series share)."""
    r = rolling_returns(nav, years)
    if len(r) < MIN_ROLLING_OBS:
        return RollingSummary(years, len(r), None, None, insufficient_data=True)
    out = RollingSummary(
        window_years=years, observations=len(r),
        first_end_date=r.index[0].date().isoformat(), last_end_date=r.index[-1].date().isoformat(),
        min_return=float(r.min()), median_return=float(r.median()), mean_return=float(r.mean()),
        max_return=float(r.max()), pct_positive=float((r > 0).mean()),
    )
    if bench is not None and len(bench):
        rb = rolling_returns(bench, years)
        both = pd.concat({"f": r, "b": rb}, axis=1, join="inner").dropna()
        if len(both) >= MIN_ROLLING_OBS:
            out.pct_beat_benchmark = float((both["f"] > both["b"]).mean())
            out.benchmark_observations = len(both)
    return out


# ---------------------------------------------------------------- SIP backtest
def xirr(cashflows: list[tuple[pd.Timestamp, float]]) -> float | None:
    """Annualised internal rate of return of dated cash flows (negative = money in, positive = money out).
    Solved by bisection on the 365-day convention used by Excel's XIRR."""
    if len(cashflows) < 2:
        return None
    amounts = np.array([a for _, a in cashflows], dtype=float)
    if not (amounts < 0).any() or not (amounts > 0).any():
        return None
    t0 = min(d for d, _ in cashflows)
    years = np.array([(pd.Timestamp(d) - t0).days / 365.0 for d, _ in cashflows])

    def npv(rate: float) -> float:
        return float(np.sum(amounts / (1 + rate) ** years))

    lo, hi = -0.9999, 1.0
    while npv(hi) > 0 and hi < 1e6:
        hi *= 2
    f_lo, f_hi = npv(lo), npv(hi)
    if f_lo * f_hi > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        f_mid = npv(mid)
        if abs(f_mid) < 1e-9 or hi - lo < 1e-12:
            break
        if f_lo * f_mid < 0:
            hi, f_hi = mid, f_mid
        else:
            lo, f_lo = mid, f_mid
    return float((lo + hi) / 2)


@dataclass
class SipResult:
    amount: float
    day_of_month: int
    requested_start: str
    start_date: str | None
    end_date: str | None
    installments: int = 0
    invested: float = 0.0
    units: float = 0.0
    final_nav: float | None = None
    value: float | None = None
    gain: float | None = None
    absolute_return: float | None = None
    xirr: float | None = None
    benchmark_value: float | None = None
    benchmark_xirr: float | None = None
    start_adjusted: bool = False
    insufficient_data: bool = False
    schedule: list = None  # [{date, nav, units, invested, value, benchmark_value}]

    def to_dict(self) -> dict:
        return asdict(self)


def _value_on_or_after(s: pd.Series, d: pd.Timestamp):
    i = s.index.searchsorted(d, side="left")
    return (s.index[i], float(s.iloc[i])) if i < len(s) else (None, None)


def _value_on_or_before(s: pd.Series, d: pd.Timestamp):
    i = s.index.searchsorted(d, side="right") - 1
    return (s.index[i], float(s.iloc[i])) if i >= 0 else (None, None)


def sip_backtest(nav: pd.Series, amount: float, start, end=None, day: int = 1,
                 bench: pd.Series | None = None) -> SipResult:
    """Invest ``amount`` every month on ``day`` (or the next date with a NAV) from ``start`` to ``end``.

    Units are bought at that day's NAV with no stamp duty, loads or taxes. The same rupee amounts are put
    into the benchmark TRI on the same dates for comparison. If ``start`` is before the NAV history begins,
    the plan starts at the first month with data and ``start_adjusted`` is set.
    """
    if amount <= 0:
        raise ValueError("SIP amount must be positive")
    day = min(max(int(day), 1), 28)
    s = _clean(nav)
    req = pd.Timestamp(start)
    res = SipResult(amount=float(amount), day_of_month=day, requested_start=req.date().isoformat(),
                    start_date=None, end_date=None, schedule=[])
    if s.empty:
        res.insufficient_data = True
        return res
    end_ts = min(pd.Timestamp(end) if end is not None else s.index[-1], s.index[-1])
    first = pd.Timestamp(year=req.year, month=req.month, day=day)
    if first < req:
        first += pd.DateOffset(months=1)
    if first < s.index[0]:
        res.start_adjusted = True
        first = pd.Timestamp(year=s.index[0].year, month=s.index[0].month, day=day)
        if first < s.index[0]:
            first += pd.DateOffset(months=1)
    b = _clean(bench) if bench is not None and len(bench) else None
    units = b_units = invested = 0.0
    flows, b_flows = [], []
    k = 0
    while True:
        sched = first + pd.DateOffset(months=k)
        if sched > end_ts:
            break
        d, px = _value_on_or_after(s, sched)
        if d is None or d > end_ts:
            break
        units += amount / px
        invested += amount
        flows.append((d, -amount))
        bv = None
        if b is not None:
            bd, bpx = _value_on_or_after(b, d)
            if bd is not None and (bd - d).days <= START_TOLERANCE_DAYS:
                b_units += amount / bpx
                b_flows.append((bd, -amount))
                bv = b_units * bpx
        res.schedule.append({"date": d.date().isoformat(), "nav": px, "units": amount / px,
                             "invested": invested, "value": units * px, "benchmark_value": bv})
        k += 1
    if not flows:
        res.insufficient_data = True
        return res
    last_d, last_px = _value_on_or_before(s, end_ts)
    res.start_date = flows[0][0].date().isoformat()
    res.end_date = last_d.date().isoformat()
    res.installments = len(flows)
    res.invested = invested
    res.units = units
    res.final_nav = last_px
    res.value = units * last_px
    res.gain = res.value - invested
    res.absolute_return = res.value / invested - 1
    res.xirr = xirr(flows + [(last_d, res.value)])
    if b is not None and len(b_flows) == len(flows):
        bd, bpx = _value_on_or_before(b, last_d)
        if bd is not None:
            res.benchmark_value = b_units * bpx
            res.benchmark_xirr = xirr(b_flows + [(bd, res.benchmark_value)])
    return res
