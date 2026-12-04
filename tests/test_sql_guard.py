import pytest

from fundsense.tools.sql_guard import UnsafeSQL, validate


@pytest.mark.parametrize("sql", [
    "SELECT scheme_name FROM schemes WHERE category = 'Flexi Cap Fund'",
    "SELECT s.scheme_name, t.ter FROM schemes s JOIN latest_ter t USING (scheme_code) WHERE t.ter < 1",
    "WITH x AS (SELECT scheme_code FROM fund_metrics WHERE period_years=3 AND outperformance > 0) "
    "SELECT s.scheme_name FROM schemes s JOIN x USING (scheme_code)",
    "select count(*) from schemes",
])
def test_allows_safe_selects(sql):
    out = validate(sql)
    assert out.upper().startswith(("SELECT", "WITH"))
    assert "LIMIT" in out.upper()


@pytest.mark.parametrize("sql", [
    "DROP TABLE schemes",
    "DELETE FROM schemes",
    "UPDATE schemes SET scheme_name='x'",
    "INSERT INTO schemes VALUES (1)",
    "SELECT * FROM schemes; DROP TABLE schemes",
    "SELECT * FROM pg_catalog.pg_roles",
    "SELECT * FROM pg_user",
    "SELECT * FROM nav_history",            # not approved for text-to-SQL
    "SELECT * FROM chunks",
    "SELECT pg_sleep(10)",
    "SELECT pg_read_file('/etc/passwd')",
    "SELECT current_setting('server_version')",
    "SELECT * INTO newtab FROM schemes",
    "COPY schemes TO '/tmp/x'",
    "SELECT * FROM information_schema.tables",
    "",
])
def test_blocks_unsafe(sql):
    with pytest.raises(UnsafeSQL):
        validate(sql)


def test_caps_limit():
    assert "LIMIT 200" in validate("SELECT * FROM schemes LIMIT 100000")
    assert "LIMIT 5" in validate("SELECT * FROM schemes LIMIT 5")
