"""Overlap math, disclosure-file layout parsing and scheme matching. The tables here are built in the test to
exercise file layouts only; they are not fund data and are never stored."""
from datetime import date

import pandas as pd
import pytest

from fundsense.holdings import Position, overlap
from fundsense.ingest.daily import holdings_due
from fundsense.ingest.portfolios import _scheme_key, clean_name, match_schemes, month_vars, parse_sheet


def _p(isin, w):
    return Position(isin, isin, None, w)


def test_overlap_is_sum_of_smaller_weights():
    a = {"A": _p("A", 10), "B": _p("B", 5), "C": _p("C", 2)}
    b = {"A": _p("A", 4), "C": _p("C", 6), "D": _p("D", 9)}
    o = overlap(a, b)
    assert o["overlap_pct"] == pytest.approx(4 + 2)
    assert o["common_count"] == 2
    assert [c["isin"] for c in o["common"]] == ["A", "C"]        # sorted by shared weight
    assert o["common_weight_a"] == pytest.approx(12) and o["common_weight_b"] == pytest.approx(10)


def test_overlap_identical_and_disjoint():
    a = {"A": _p("A", 60), "B": _p("B", 40)}
    assert overlap(a, a)["overlap_pct"] == pytest.approx(100)
    assert overlap(a, {"Z": _p("Z", 100)})["overlap_pct"] == 0
    assert overlap({}, a)["common"] == []


def _layout(rows):
    width = max(len(r) for r in rows)
    return pd.DataFrame([r + [None] * (width - len(r)) for r in rows])


def test_parse_sheet_finds_blocks_title_and_date():
    df = _layout([
        ["Example Mutual Fund"],
        ["SCHEME NAME :", None, "Example Flexi Cap Fund (An open ended dynamic equity scheme)"],
        ["Portfolio as on October 31, 2026"],
        ["Name of the Instrument", "ISIN", "Industry", "Quantity", "Market Value", "% to Net Assets"],
        ["Equity & Equity related"],
        ["Alpha Ltd.£", "INE000A01011", "Banks", 10, 100.0, 7.5],
        ["Beta Ltd", "INE000B01012", "IT - Software", 5, 50.0, "2.25%"],
        ["Sub Total", None, None, None, 150.0, 9.75],
    ])
    hs = parse_sheet(df, "Sheet1")
    assert [h.isin for h in hs] == ["INE000A01011", "INE000B01012"]
    assert hs[0].instrument == "Alpha Ltd." and hs[0].industry == "Banks"
    assert hs[1].weight == pytest.approx(2.25)
    assert hs[0].as_of == date(2026, 10, 31)
    assert "Flexi Cap" in hs[0].scheme_title


def test_parse_sheet_scales_fractions_to_percent():
    df = _layout([
        ["Example Small Cap Fund", None, None, "2026-10-31"],
        ["Name of Instrument", "ISIN Code", "% to NAV"],
        ["Gamma Ltd", "INE000C01013", 0.0749],
        ["Delta Ltd", "INE000D01014", 0.0251],
    ])
    hs = parse_sheet(df, "S")
    assert [round(h.weight, 2) for h in hs] == [7.49, 2.51]


def test_parse_sheet_two_schemes_on_one_sheet():
    df = _layout([
        ["Example Mid Cap Fund"],
        ["Instrument", "ISIN", "% to Net Assets"],
        ["Alpha Ltd", "INE000A01011", 50.0],
        [None],
        ["Example Value Fund"],
        ["Instrument", "ISIN", "% to Net Assets"],
        ["Beta Ltd", "INE000B01012", 40.0],
    ])
    hs = parse_sheet(df, "S")
    assert {h.scheme_title for h in hs} == {"Example Mid Cap Fund", "Example Value Fund"}


def test_scheme_key_and_matching():
    assert _scheme_key("SCHEME: Example Flexi Cap Fund (An open ended\nequity scheme)") == _scheme_key(
        "Example Flexi Cap Fund - Direct Plan - Growth")
    schemes = [{"scheme_code": 1, "scheme_name": "Example Flexi Cap Fund - Direct Plan - Growth"},
               {"scheme_code": 2, "scheme_name": "Example Small Cap Fund - Direct Plan - Growth"}]
    m = match_schemes(["EXAMPLE FLEXI CAP FUND", "Example Smallcap Fund", "Example Gold ETF"], schemes, ["example"])
    assert m == {"EXAMPLE FLEXI CAP FUND": 1, "Example Smallcap Fund": 2}


def test_clean_name_and_month_vars():
    assert clean_name("  Infosys   Ltd*  ") == "Infosys Ltd"
    v = month_vars(date(2026, 10, 1))
    assert (v["dd"], v["ord"], v["Mon"], v["next_year"], v["next_mm"]) == (31, "st", "Oct", 2026, "11")
    assert month_vars(date(2026, 12, 1))["next_year"] == 2027
    assert month_vars(date(2027, 2, 1))["dd"] == 28


def test_holdings_due():
    assert holdings_due({"holdings": None}, date(2026, 12, 2))
    assert not holdings_due({"holdings": date(2026, 10, 31)}, date(2026, 12, 5))     # November files not out yet
    assert holdings_due({"holdings": date(2026, 10, 31)}, date(2026, 12, 9))
    assert not holdings_due({"holdings": date(2026, 11, 30)}, date(2026, 12, 20))


def test_heuristic_plan_detects_overlap():
    from fundsense.agent.graph import heuristic_plan
    assert "overlap" in heuristic_plan("What is the overlap between Parag Parikh Flexi Cap and HDFC Flexi Cap?")["intents"]
    assert "overlap" in heuristic_plan("common stocks in SBI Small Cap and Nippon India Small Cap")["intents"]
    assert "overlap" not in heuristic_plan("3 year CAGR of HDFC Mid Cap")["intents"]


def test_listing_files_keeps_this_months_files_for_our_schemes():
    from fundsense.ingest.portfolios import listing_files

    class Resp:
        def json(self):
            return {"Data": [
                {"Title": "Portfolio Details as on 31st October 2026 for Example Flexi Cap Fund", "URL": "/p/ff_oct2026.xlsx"},
                {"Title": "Portfolio Details as on 30th September 2026 for Example Flexi Cap Fund", "URL": "/p/ff_sep2026.xlsx"},
                {"Title": "Portfolio Details as on 31st October 2026 for Example Gold ETF", "URL": "/p/gold_oct2026.xlsx"},
            ]}

    class Client:
        def post(self, url, json):
            return Resp()

    mine = [{"scheme_code": 7, "scheme_name": "Example Flexi Cap Fund - Direct Plan - Growth"}]
    got = listing_files(Client(), {"url": "https://amc.example/api/list"}, month_vars(date(2026, 10, 1)), mine, ["example"])
    assert got == {"https://amc.example/p/ff_oct2026.xlsx": 7}


def test_file_scheme_name_and_stacked_titles():
    from fundsense.ingest.portfolios import file_scheme_name
    assert file_scheme_name("https://x/portfolios/document-31102026/hsbc-large-mid-cap-fund-31-oct-2026.xlsx") == "hsbc large mid cap fund"
    df = _layout([
        ["Example Mutual Fund\nExample Large Cap Fund\n(An open ended equity scheme)"],
        ["Name of the Instrument", "ISIN", "Percentage to Net Assets"],
        ["Alpha Ltd", "INE000A01011", 0.6],
        ["Beta Ltd", "INE000B01012", 0.4],
    ])
    hs = parse_sheet(df, "HEEQTF")
    assert {h.scheme_title for h in hs} == {"Example Large Cap Fund"}
    assert [h.weight for h in hs] == [60.0, 40.0]


def test_title_skips_product_label_text():
    df = _layout([
        ["Example ELSS Tax Saver Fund"],
        ["•An equity linked savings scheme (ELSS) investing predominantly in equity"],
        ["*Investors should consult their financial advisors if in doubt about whether the product is suitable for them"],
        ["Instrument", "ISIN Code", "% to NAV"],
        ["Alpha Ltd", "INE000A01011", 5.0],
    ])
    assert parse_sheet(df, "S")[0].scheme_title == "Example ELSS Tax Saver Fund"
