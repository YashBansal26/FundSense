"""Closed-form checks for rolling returns, XIRR and the SIP backtest.

Every series here is built so the right answer is known exactly (constant growth, flat NAV),
so the tests check the formulas, not any fund.
"""
import numpy as np
import pandas as pd
import pytest

from fundsense.metrics import engine


def growth(rate, start="2015-01-01", end="2021-01-01", basis=365.25, freq="D"):
    idx = pd.date_range(start, end, freq=freq)
    days = (idx - idx[0]).days.to_numpy()
    return pd.Series(100 * (1 + rate) ** (days / basis), index=idx)


# ------------------------------------------------------------ rolling returns
def test_rolling_returns_constant_growth_equal_the_rate():
    r = engine.rolling_returns(growth(0.12), 3)
    assert len(r) > 0
    assert np.allclose(r.to_numpy(), 0.12, atol=1e-10)


def test_rolling_returns_first_window_ends_on_first_anniversary():
    s = growth(0.08, "2019-01-01", "2021-12-31")
    r = engine.rolling_returns(s, 1)
    assert r.index[0] == pd.Timestamp("2020-01-01")
    assert r.index[-1] == pd.Timestamp("2021-12-31")


def test_rolling_returns_skip_windows_without_a_nearby_start():
    s = growth(0.1, "2019-01-01", "2021-12-31")
    s = s[(s.index < "2019-06-01") | (s.index > "2019-09-01")]   # three-month hole in the data
    r = engine.rolling_returns(s, 1)
    assert not ((r.index > "2020-06-10") & (r.index < "2020-09-01")).any()


def test_rolling_summary_beat_rate_and_positive_share():
    fund, bench = growth(0.12), growth(0.10)
    s = engine.rolling_summary(fund, 3, bench)
    assert s.pct_beat_benchmark == 1.0 and s.pct_positive == 1.0
    assert s.median_return == pytest.approx(0.12)
    assert engine.rolling_summary(bench, 3, fund).pct_beat_benchmark == 0.0


def test_rolling_summary_insufficient_when_history_too_short():
    s = engine.rolling_summary(growth(0.1, "2020-01-01", "2021-01-10"), 3)
    assert s.insufficient_data and s.observations == 0


# ------------------------------------------------------------ XIRR
def test_xirr_single_year():
    t0 = pd.Timestamp("2020-01-01")
    assert engine.xirr([(t0, -100.0), (t0 + pd.Timedelta(days=365), 110.0)]) == pytest.approx(0.10, abs=1e-9)


def test_xirr_monthly_flows_at_known_rate():
    rate, t_end = 0.15, pd.Timestamp("2024-01-01")
    dates = pd.date_range("2020-01-01", periods=48, freq="MS")
    fv = sum(1000 * (1 + rate) ** ((t_end - d).days / 365) for d in dates)
    flows = [(d, -1000.0) for d in dates] + [(t_end, fv)]
    assert engine.xirr(flows) == pytest.approx(rate, abs=1e-8)


def test_xirr_needs_both_signs():
    t0 = pd.Timestamp("2020-01-01")
    assert engine.xirr([(t0, -100.0), (t0 + pd.Timedelta(days=30), -100.0)]) is None


# ------------------------------------------------------------ SIP backtest
def test_sip_flat_nav_returns_what_was_invested():
    nav = pd.Series(10.0, index=pd.date_range("2020-01-01", "2021-12-31", freq="D"))
    r = engine.sip_backtest(nav, 5000, "2020-01-01", "2020-12-31")
    assert r.installments == 12 and r.invested == 60000
    assert r.units == pytest.approx(6000) and r.value == pytest.approx(60000)
    assert r.xirr == pytest.approx(0.0, abs=1e-9)


def test_sip_xirr_matches_constant_nav_growth():
    nav = growth(0.12, "2018-01-01", "2024-06-30", basis=365)
    r = engine.sip_backtest(nav, 5000, "2018-01-01", "2024-01-01")
    assert r.installments == 73
    assert r.xirr == pytest.approx(0.12, abs=1e-8)
    assert r.value > r.invested


def test_sip_moves_installment_to_next_nav_date():
    nav = pd.Series(10.0, index=pd.bdate_range("2023-01-02", "2023-12-29"))  # weekdays only
    r = engine.sip_backtest(nav, 1000, "2023-04-01", "2023-04-30")         # 1 Apr 2023 was a Saturday
    assert r.schedule[0]["date"] == "2023-04-03"


def test_sip_start_before_history_is_adjusted_and_flagged():
    nav = growth(0.1, "2021-03-15", "2022-03-15")
    r = engine.sip_backtest(nav, 2000, "2018-01-01")
    assert r.start_adjusted
    assert r.start_date == "2021-04-01"


def test_sip_benchmark_gets_the_same_cash_flows():
    fund, bench = growth(0.14, "2019-01-01", "2023-01-01", basis=365), growth(0.10, "2019-01-01", "2023-01-01", basis=365)
    r = engine.sip_backtest(fund, 3000, "2019-01-01", bench=bench)
    assert r.benchmark_xirr == pytest.approx(0.10, abs=1e-8)
    assert r.benchmark_value < r.value


def test_sip_rejects_non_positive_amount():
    with pytest.raises(ValueError):
        engine.sip_backtest(growth(0.1), 0, "2020-01-01")
