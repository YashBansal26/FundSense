"""Deterministic number formatting. Tool outputs carry these display strings,
and the answer may only use numbers that appear in them."""
from __future__ import annotations

import math

PCT_FIELDS = {"cagr", "volatility", "max_drawdown", "alpha", "tracking_error", "benchmark_cagr",
              "outperformance", "risk_free_rate"}
RATIO_FIELDS = {"sharpe", "sortino", "beta"}


def fmt_value(field: str, value):
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "n/a"
    if field in PCT_FIELDS:
        return f"{value * 100:.2f}%"
    if field in RATIO_FIELDS:
        return f"{value:.2f}"
    if field == "ter":
        return f"{float(value):.2f}%"
    if field == "nav":
        return f"{float(value):.4f}"
    if isinstance(value, float):
        return f"{value:.2f}"
    return value


def display_row(row: dict) -> dict:
    return {k: fmt_value(k, v) for k, v in row.items()}
