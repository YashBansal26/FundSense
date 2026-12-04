"""Cross-checks the metrics engine against the independent implementation in
eval/ground_truth.py on the real AMFI/Nifty data in the database."""
import os

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("FUNDSENSE_DB_TESTS") != "1", reason="needs Postgres with data")


def _schemes():
    import psycopg

    from fundsense.config import get_settings
    with psycopg.connect(get_settings().database_url) as c:
        return c.execute("""SELECT s.scheme_code, s.benchmark FROM schemes s
                            WHERE EXISTS (SELECT 1 FROM nav_history n WHERE n.scheme_code=s.scheme_code)
                            ORDER BY s.scheme_code LIMIT 40""").fetchall()


@pytest.mark.parametrize("years", [1, 3, 5])
def test_engine_matches_independent_ground_truth(years):
    from eval import ground_truth as gt
    from fundsense.metrics.service import compute_for_scheme
    rows = _schemes()
    if not rows:
        pytest.skip("no NAV data loaded")
    checked = 0
    for code, bench in rows:
        truth = gt.fund_truth(code, years, bench)
        m = compute_for_scheme(code, years, readonly=False)
        if truth is None:
            assert m.insufficient_data
            continue
        checked += 1
        assert m.cagr == pytest.approx(truth["cagr"], abs=1e-9)
        assert m.max_drawdown == pytest.approx(truth["max_drawdown"], abs=1e-9)
        assert m.sharpe == pytest.approx(truth["sharpe"], abs=1e-6)
        assert m.volatility == pytest.approx(truth["volatility"], abs=1e-9)
        if "outperformance" in truth:
            assert m.outperformance == pytest.approx(truth["outperformance"], abs=1e-9)
    assert checked > 0
