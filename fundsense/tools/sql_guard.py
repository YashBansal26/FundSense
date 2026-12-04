"""Validates LLM-written SQL before it runs.

Defence in depth: this check, plus a Postgres role that can only SELECT the
approved tables, plus read-only transactions and a statement timeout.
"""
from __future__ import annotations

import sqlglot
from sqlglot import exp

ALLOWED_TABLES = {"schemes", "fund_metrics", "fund_rolling", "latest_holdings", "latest_nav", "latest_ter",
                  "ter_history", "benchmarks"}
BLOCKED_FUNCTION_PREFIXES = ("pg_", "lo_", "dblink", "set_config", "current_setting", "query_to_xml",
                             "xpath", "txid_", "inet_", "version")
MAX_LIMIT = 200


class UnsafeSQL(ValueError):
    pass


def _function_name(node: exp.Expression) -> str:
    if isinstance(node, exp.Anonymous):
        return str(node.this).lower()
    return (node.sql_name() if hasattr(node, "sql_name") else node.key).lower()


def validate(sql: str, max_limit: int = MAX_LIMIT) -> str:
    """Returns a normalised, LIMITed query or raises UnsafeSQL."""
    if not sql or not sql.strip():
        raise UnsafeSQL("empty query")
    try:
        statements = [s for s in sqlglot.parse(sql, read="postgres") if s is not None]
    except sqlglot.errors.ParseError as e:
        raise UnsafeSQL(f"could not parse SQL: {e}") from e
    if len(statements) != 1:
        raise UnsafeSQL("exactly one statement is allowed")
    tree = statements[0]
    if not isinstance(tree, (exp.Select, exp.Union, exp.Intersect, exp.Except)):
        raise UnsafeSQL(f"only SELECT queries are allowed (got {tree.key.upper()})")
    for bad in (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter, exp.Command,
                exp.Into, exp.Lock, exp.Set, exp.Merge, exp.TruncateTable, exp.Grant):
        if tree.find(bad) is not None:
            raise UnsafeSQL(f"{bad.__name__} is not allowed")
    cte_names = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    for t in tree.find_all(exp.Table):
        name = t.name.lower()
        if t.args.get("db") or t.args.get("catalog"):
            schema = (t.args.get("db").name if t.args.get("db") else "").lower()
            if schema not in ("", "public"):
                raise UnsafeSQL(f"schema '{schema}' is not allowed")
        if name not in ALLOWED_TABLES and name not in cte_names:
            raise UnsafeSQL(f"table '{name}' is not in the approved list: {sorted(ALLOWED_TABLES)}")
    for f in tree.find_all(exp.Func):
        fname = _function_name(f)
        if fname.startswith(BLOCKED_FUNCTION_PREFIXES):
            raise UnsafeSQL(f"function '{fname}' is not allowed")
    # enforce a row limit on the outermost query
    limit = tree.args.get("limit")
    if limit is None:
        tree = tree.limit(max_limit)
    else:
        try:
            n = int(limit.expression.this) if limit.expression is not None else max_limit + 1
        except (TypeError, ValueError, AttributeError):
            n = max_limit + 1
        if n > max_limit:
            tree = tree.limit(max_limit)
    return tree.sql(dialect="postgres")
