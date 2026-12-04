"""Unit tests for the metrics engine.

These are mathematical checks: each input series is constructed so that the
correct answer is known in closed form (e.g. a series that grows by exactly
1% a day). They test the formulas, not any fund. Real-data checks against an
independent implementation live in tests/test_metrics_realdata.py.
"""
import math

import numpy as np
import pandas as pd
import pytest

from fundsense.metrics import engine


def bdays(n, start="2020-01-01"):
    return pd.bdate_range(start, periods=n)


def from_returns(returns, start_value=100.0, start="2020-01-01"):
    values = start_value * np.cumprod(np.concatenate([[1.0], 1 + np.asarray(returns, dtype=float)]))
    return pd.Series(values, index=bdays(len(values), start))


def test_cagr_doubling_over_exactly_one_year_calendar():
    s = pd.Series([100.0, 200.0], index=pd.to_datetime(["2021-01-01", "2022-01-01"]))
    # 365 days vs 365.25-day year: (2) ** (365.25/365) - 1
    assert engine.cagr(s) == pytest.approx(2 ** (365.25 / 365) - 1, rel=1e-12)


def test_cagr_flat_is_zero():
    s = pd.Series([50.0, 50.0], index=pd.to_datetime(["2020-01-01", "2023-01-01"]))
    assert engine.cagr(s) == pytest.approx(0.0)


def test_cagr_needs_two_points():
    assert engine.cagr(pd.Series([1.0], index=pd.to_datetime(["2020-01-01"]))) is None


def test_volatility_zero_for_constant_growth():
    s = from_returns([0.001] * 100)
    assert engine.volatility(s) == pytest.approx(0.0, abs=1e-12)


def test_volatility_alternating_returns():
    r = np.array([0.01, -0.01] * 50)
    s = from_returns(r)
    expected = np.std(r, ddof=1) * math.sqrt(252)
    assert engine.volatility(s) == pytest.approx(expected, rel=1e-9)


def test_volatility_insufficient():
    assert engine.volatility(from_returns([0.01] * 5)) is None


def test_sharpe_matches_formula():
    r = np.array([0.02, -0.01, 0.005, 0.0] * 25)
    rf = 0.06
    rf_d = (1 + rf) ** (1 / 252) - 1
    ex = r - rf_d
    expected = ex.mean() / ex.std(ddof=1) * math.sqrt(252)
    assert engine.sharpe(from_returns(r), rf) == pytest.approx(expected, rel=1e-9)


def test_sharpe_none_when_no_variance():
    assert engine.sharpe(from_returns([0.001] * 50), 0.05) is None


def test_sortino_matches_formula():
    r = np.array([0.02, -0.01, 0.005, -0.003] * 25)
    rf = 0.0
    expected = r.mean() / math.sqrt(np.mean(np.minimum(r, 0) ** 2)) * math.sqrt(252)
    assert engine.sortino(from_returns(r), rf) == pytest.approx(expected, rel=1e-9)


def test_sortino_none_without_downside():
    assert engine.sortino(from_returns([0.01, 0.02] * 20), 0.0) is None


def test_max_drawdown_known_path():
    s = pd.Series([100, 120, 90, 130, 65, 140], index=bdays(6), dtype=float)
    # worst fall: 130 -> 65 = -50%
    assert engine.max_drawdown(s) == pytest.approx(-0.5)


def test_max_drawdown_monotonic_up_is_zero():
    s = pd.Series([1, 2, 3, 4], index=bdays(4), dtype=float)
    assert engine.max_drawdown(s) == 0.0


def test_beta_two_times_benchmark():
    rb = np.array([0.01, -0.02, 0.015, -0.005] * 20)
    b = from_returns(rb)
    f = from_returns(2 * rb)
    assert engine.beta(f, b) == pytest.approx(2.0, rel=1e-9)


def test_alpha_constant_excess_with_beta_one():
    rb = np.array([0.01, -0.02, 0.015, -0.005] * 20)
    c = 0.0002
    b = from_returns(rb)
    f = from_returns(rb + c)
    assert engine.beta(f, b) == pytest.approx(1.0, rel=1e-9)
    assert engine.alpha(f, b, 0.05) == pytest.approx(c * 252, rel=1e-6)


def test_tracking_error_zero_for_identical():
    rb = np.array([0.01, -0.02, 0.015, -0.005] * 20)
    assert engine.tracking_error(from_returns(rb), from_returns(rb)) == pytest.approx(0.0, abs=1e-12)


def test_tracking_error_formula():
    rb = np.array([0.01, -0.02, 0.015, -0.005] * 20)
    rf_ = rb + np.array([0.001, -0.001] * 40)
    expected = np.std(rf_ - rb, ddof=1) * math.sqrt(252)
    assert engine.tracking_error(from_returns(rf_), from_returns(rb)) == pytest.approx(expected, rel=1e-9)


def test_aligned_returns_use_common_dates_only():
    b = pd.Series([100, 110, 121, 133.1], index=pd.to_datetime(["2020-01-01", "2020-01-02", "2020-01-03", "2020-01-06"]))
    f = pd.Series([10, 12.1], index=pd.to_datetime(["2020-01-01", "2020-01-03"]))
    df = engine._aligned_returns(f, b)
    assert len(df) == 1
    assert df["b"].iloc[0] == pytest.approx(0.21)
    assert df["f"].iloc[0] == pytest.approx(0.21)


def test_trailing_window_insufficient_history():
    s = pd.Series(1.0, index=pd.bdate_range("2023-01-02", "2024-06-28"))
    assert engine.trailing_window(s, 3) is None
    assert engine.trailing_window(s, 1) is not None


def test_trailing_window_starts_on_or_before_target():
    idx = pd.bdate_range("2019-01-01", "2024-12-31")
    s = pd.Series(np.arange(1, len(idx) + 1, dtype=float), index=idx)
    w = engine.trailing_window(s, 3)
    assert w.index[-1] == pd.Timestamp("2024-12-31")
    assert w.index[0] <= pd.Timestamp("2021-12-31")
    assert w.index[0] > pd.Timestamp("2021-12-24")


def test_compute_all_marks_insufficient():
    s = pd.Series([1.0, 1.1], index=pd.to_datetime(["2024-01-01", "2024-02-01"]))
    m = engine.compute_all(s, 3, 0.06)
    assert m.insufficient_data and m.cagr is None


def test_compute_all_outperformance_is_difference():
    idx = pd.bdate_range("2020-01-01", "2023-06-30")
    n = len(idx)
    rb = np.tile([0.002, -0.001, 0.0015, -0.0005], n // 4 + 1)[: n - 1]
    b = from_returns(rb, start="2020-01-01")
    f = from_returns(rb * 1.2 + 0.0001, start="2020-01-01")
    m = engine.compute_all(f, 3, 0.06, b)
    assert not m.insufficient_data
    assert m.outperformance == pytest.approx(m.cagr - m.benchmark_cagr)
    assert m.beta == pytest.approx(1.2, rel=1e-6)


def test_rejects_non_positive_values():
    with pytest.raises(ValueError):
        engine.cagr(pd.Series([1.0, 0.0], index=bdays(2)))
