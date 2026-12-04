from fundsense.agent.validator import validate_answer

TOOLS = [{
    "tool": "get_metrics",
    "rows": [{"scheme_name": "Parag Parikh Flexi Cap Fund - Direct Plan - Growth", "cagr": "18.42%",
              "max_drawdown": "-12.31%", "sharpe": "1.35"}],
    "raw_rows": [{"cagr": 0.18421, "max_drawdown": -0.12314, "sharpe": 1.3512}],
}]


def test_accepts_numbers_from_tools():
    r = validate_answer("Its 3-year CAGR was 18.42% with a Sharpe of 1.35 [1].", TOOLS, "3 year cagr?")
    assert r.ok, r.unsupported


def test_accepts_rounded_values_and_drawdown_sign():
    r = validate_answer("CAGR about 18.4%; the worst fall was 12.3%.", TOOLS)
    assert r.ok, r.unsupported


def test_rejects_invented_number():
    r = validate_answer("Its CAGR was 21.7% and expense ratio 0.63%.", TOOLS)
    assert not r.ok
    assert "21.7" in r.unsupported and "0.63" in r.unsupported


def test_ignores_years_dates_and_citations():
    r = validate_answer("As of 2026-11-28 (since 2021), CAGR 18.42% [2].", TOOLS)
    assert r.ok, r.unsupported


def test_fund_name_numbers_are_allowed_when_in_tools():
    tools = [{"rows": [{"scheme_name": "Motilal Oswal Nifty 500 Index Fund"}]}]
    assert validate_answer("Motilal Oswal Nifty 500 Index Fund", tools).ok
