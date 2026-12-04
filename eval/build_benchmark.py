"""Builds eval/benchmark.jsonl from the REAL data in the database.

Question templates are filled with real funds/categories, and every expected
answer is computed with eval/ground_truth.py (independent of FundSense).
Document and adversarial questions come from the hand-written YAML files.
"""
from __future__ import annotations

import json
import random
from pathlib import Path

import numpy as np
import psycopg
import yaml

from eval import ground_truth as gt
from fundsense.config import get_settings

OUT = Path("eval/benchmark.jsonl")
rng = random.Random(42)


def short(name: str) -> str:
    return name.split(" - ")[0].replace(" Fund", "").strip() + " Fund"


def load():
    with psycopg.connect(get_settings().database_url) as c:
        schemes = c.execute("SELECT scheme_code, scheme_name, amc, category, benchmark FROM schemes").fetchall()
        ter = dict(c.execute("SELECT DISTINCT ON (scheme_code) scheme_code, ter FROM ter_history "
                             "ORDER BY scheme_code, month DESC").fetchall())
    return [dict(zip(["code", "name", "amc", "category", "benchmark"], s)) for s in schemes], {k: float(v) for k, v in ter.items()}


def main():
    schemes, ter = load()
    truth = {(s["code"], y): gt.fund_truth(s["code"], y, s["benchmark"]) for s in schemes for y in (1, 3, 5)}
    cats = sorted({s["category"] for s in schemes})
    items = []

    # --- 30 screening
    screening = []
    for cat in cats:
        members = [s for s in schemes if s["category"] == cat]
        ters = [ter[s["code"]] for s in members if s["code"] in ter]
        if len(ters) >= 3:
            thr = round(float(np.median(ters)), 1)
            screening.append({"question": f"Which {cat.lower().replace(' fund', '')} funds have an expense ratio below {thr}%?",
                              "expected_codes": sorted(s["code"] for s in members if ter.get(s["code"], 99) < thr)})
        with3 = [s for s in members if truth[(s["code"], 3)]]
        if len(with3) >= 5:
            top = sorted(with3, key=lambda s: truth[(s["code"], 3)]["cagr"], reverse=True)[:5]
            screening.append({"question": f"What are the top 5 {cat.lower().replace(' fund', '')} funds by 3-year CAGR?",
                              "expected_codes": [s["code"] for s in top], "ordered": True})
            beat = [s["code"] for s in with3 if truth[(s["code"], 3)].get("outperformance", -1) > 0]
            screening.append({"question": f"Which {cat.lower().replace(' fund', '')} funds beat {members[0]['benchmark']} TRI over 3 years?",
                              "expected_codes": sorted(beat)})
        amcs = sorted({s["amc"] for s in members})
        if amcs:
            a = rng.choice(amcs)
            screening.append({"question": f"List the {cat.lower().replace(' fund', '')} schemes from {a} that you track.",
                              "expected_codes": sorted(s["code"] for s in members if s["amc"] == a)})
    rng.shuffle(screening)
    for i, q in enumerate(screening[:30], 1):
        items.append({"id": f"sql-{i:02d}", "type": "screening", **q})

    # --- 20 metric calculations
    metric_pool = [(s, y, m) for s in schemes for y in (1, 3, 5) if truth[(s["code"], y)]
                   for m in ("cagr", "max_drawdown", "sharpe", "volatility")]
    rng.shuffle(metric_pool)
    label = {"cagr": "CAGR", "max_drawdown": "maximum drawdown", "sharpe": "Sharpe ratio", "volatility": "annualised volatility"}
    for i, (s, y, m) in enumerate(metric_pool[:20], 1):
        items.append({"id": f"calc-{i:02d}", "type": "metric", "question": f"What is the {y}-year {label[m]} of {short(s['name'])}?",
                      "scheme_code": s["code"], "metric": m, "period_years": y,
                      "expected": truth[(s["code"], y)][m], "unit": "ratio" if m == "sharpe" else "pct"})

    # --- 15 multi-step
    multi = []
    for cat in cats:
        members = [s for s in schemes if s["category"] == cat and truth[(s["code"], 3)]]
        if len(members) < 4:
            continue
        for ref in rng.sample(members, k=min(3, len(members))):
            rdd = truth[(ref["code"], 3)]["max_drawdown"]
            exp = sorted(s["code"] for s in members if s["code"] != ref["code"]
                         and truth[(s["code"], 3)].get("outperformance", -1) > 0
                         and truth[(s["code"], 3)]["max_drawdown"] > rdd)
            multi.append({"question": f"Which {cat.lower().replace(' fund', '')} funds beat {ref['benchmark']} TRI over 3 years "
                                      f"with a smaller max drawdown than {short(ref['name'])}, and what are their exit loads?",
                          "expected_codes": exp})
    rng.shuffle(multi)
    for i, q in enumerate(multi[:15], 1):
        items.append({"id": f"multi-{i:02d}", "type": "multistep", **q})

    # --- 25 documents + 10 adversarial (hand-written)
    for q in yaml.safe_load(Path("eval/doc_questions.yaml").read_text(encoding="utf-8")) or []:
        items.append({"type": "document", **q})
    for q in yaml.safe_load(Path("eval/adversarial.yaml").read_text(encoding="utf-8")) or []:
        items.append({"type": "adversarial", **q})

    OUT.write_text("\n".join(json.dumps(i, default=float) for i in items) + "\n")
    counts = {t: sum(1 for i in items if i["type"] == t) for t in ["screening", "metric", "document", "multistep", "adversarial"]}
    print(f"wrote {len(items)} questions to {OUT}: {counts}")


if __name__ == "__main__":
    main()
