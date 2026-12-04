"""Checks that every number in a draft answer appears in a tool output.

A number in the answer is accepted if, after rounding, it matches a number in
the tool outputs, the user's question, or the citation page numbers. Signs
are compared by absolute value (a drawdown of -23.4% may be written as a
23.4% fall). Citation markers like [2] and calendar years are ignored.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

NUM_RE = re.compile(r"(?<![A-Za-z0-9_])[-+−]?\d[\d,]*(?:\.\d+)?")
CITATION_RE = re.compile(r"\[\d+(?:\s*[,–-]\s*\d+)*\]")
DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}[-/ ](?:[A-Za-z]{3,9}|\d{1,2})[-/ ]\d{2,4}\b")


@dataclass
class ValidationResult:
    ok: bool
    unsupported: list[str] = field(default_factory=list)
    checked: int = 0


def _numbers(text: str) -> list[tuple[str, float, int]]:
    out = []
    for m in NUM_RE.finditer(text):
        tok = m.group(0).replace(",", "").replace("−", "-").lstrip("+")
        try:
            val = float(tok)
        except ValueError:
            continue
        decimals = len(tok.split(".")[1]) if "." in tok else 0
        out.append((m.group(0), val, decimals))
    return out


def _flatten(obj) -> str:
    return json.dumps(obj, default=str, ensure_ascii=False)


def allowed_numbers(tool_outputs: list[dict], question: str) -> set[float]:
    vals: set[float] = set()
    text = _flatten(tool_outputs) + " " + question
    for _, v, _ in _numbers(text):
        vals.add(abs(v))
    # raw decimals (e.g. cagr 0.1423) may be shown as percentages (14.23)
    for out in tool_outputs:
        for row in out.get("raw_rows", []) or []:
            for v in row.values():
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    vals.add(abs(float(v)))
                    vals.add(abs(float(v) * 100))
    return vals


def _matches(x: float, decimals: int, allowed: set[float]) -> bool:
    x = abs(x)
    for v in allowed:
        if abs(v - x) < 1e-9:
            return True
        if abs(round(v, decimals) - x) < 1e-9:
            return True
    return False


def validate_answer(answer: str, tool_outputs: list[dict], question: str = "") -> ValidationResult:
    text = CITATION_RE.sub(" ", answer)
    text = DATE_RE.sub(" ", text)
    allowed = allowed_numbers(tool_outputs, question)
    unsupported, checked = [], 0
    for raw, val, dec in _numbers(text):
        if dec == 0 and 1900 <= abs(val) <= 2100:
            continue  # calendar year
        checked += 1
        if not _matches(val, dec, allowed):
            unsupported.append(raw)
    return ValidationResult(ok=not unsupported, unsupported=unsupported, checked=checked)
