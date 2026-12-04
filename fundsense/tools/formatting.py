"""Deterministic number formatting. Tool outputs carry these display strings,
and the answer may only use numbers that appear in them."""
from __future__ import annotations

import math

PCT_FIELDS = {"cagr", "volatility", "max_drawdown", "alpha", "tracking_error", "benchmark_cagr",
              "outperformance", "risk_free_rate", "min_return", "median_return", "mean_return", "max_return",
              "pct_positive", "pct_beat_benchmark", "xirr", "benchmark_xirr", "absolute_return"}
INR_FIELDS = {"amount", "invested", "value", "gain", "benchmark_value"}


def inr(value: float) -> str:
    """Indian digit grouping, whole rupees: 1234567 -> ₹12,34,567."""
    neg = value < 0
    n = str(int(round(abs(value))))
    if len(n) > 3:
        head, tail = n[:-3], n[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        n = ",".join(groups + [tail])
    return ("-" if neg else "") + "₹" + n
RATIO_FIELDS = {"sharpe", "sortino", "beta"}


def fmt_value(field: str, value):
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "n/a"
    if field in PCT_FIELDS:
        return f"{value * 100:.2f}%"
    if field in RATIO_FIELDS:
        return f"{value:.2f}"
    if field in INR_FIELDS:
        return inr(float(value))
    if field == "units":
        return f"{float(value):.3f}"
    if field == "final_nav":
        return f"{float(value):.4f}"
    if field == "ter":
        return f"{float(value):.2f}%"
    if field == "nav":
        return f"{float(value):.4f}"
    if isinstance(value, float):
        return f"{value:.2f}"
    return value


def display_row(row: dict) -> dict:
    return {k: fmt_value(k, v) for k, v in row.items()}
