"""Keyword fallback planner and number formatting for the new tools."""
from fundsense.agent.graph import heuristic_plan
from fundsense.tools.formatting import fmt_value, inr


def test_inr_uses_indian_grouping():
    assert inr(1209850.75) == "₹12,09,851"
    assert inr(5000) == "₹5,000"
    assert inr(999) == "₹999"
    assert inr(123456789) == "₹12,34,56,789"
    assert inr(-54000) == "-₹54,000"


def test_new_fields_are_formatted():
    assert fmt_value("xirr", 0.17513) == "17.51%"
    assert fmt_value("pct_beat_benchmark", 0.5685) == "56.85%"
    assert fmt_value("invested", 540000) == "₹5,40,000"


def test_fallback_plan_detects_sip_with_amount_and_year():
    p = heuristic_plan("What would a Rs 10,000 monthly SIP in Axis Midcap since 2016 be worth?")
    assert "sip" in p["intents"]
    assert p["sip"]["amount"] == 10000 and p["sip"]["start_date"] == "2016-01-01"


def test_fallback_plan_detects_rolling_returns():
    assert "rolling" in heuristic_plan("How consistent are HDFC Mid Cap 3 year rolling returns?")["intents"]
