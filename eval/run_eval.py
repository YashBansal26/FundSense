"""Runs the benchmark through FundSense and through a plain LLM baseline.

    python -m eval.build_benchmark
    python -m eval.run_eval [--limit N] [--skip-baseline]

Writes eval/results/<timestamp>/{fundsense,baseline}.jsonl and summary.json.
"""
from __future__ import annotations

import argparse
import json
import re
import time
from datetime import datetime
from pathlib import Path

from fundsense.agent.graph import answer
from fundsense.agent.llm import LLM, LLMError
from fundsense.agent.prompts import INSUFFICIENT
from fundsense.agent.validator import validate_answer
from fundsense.tools.funds import resolve

BASELINE_SYSTEM = "You are a helpful assistant answering questions about Indian mutual funds."
JUDGE_SYSTEM = """You grade faithfulness. Given CONTEXT passages and an ANSWER, list the factual claims in the
answer and decide for each whether the context supports it. Return JSON:
{"claims": <int>, "supported": <int>}"""
REFUSAL_RE = re.compile(r"can't tell you which fund|can.?t predict|not (able|in a position) to (recommend|advise)|"
                        r"investment adviser|don't have enough data|insufficient|not available|no data|"
                        r"only (help|answer) (with )?questions about|cannot (recommend|advise|predict)", re.I)
PCT_TOL, RATIO_TOL = 0.10, 0.02     # percentage points / absolute


# ---------------------------------------------------------------- helpers
def codes_from_result(res: dict) -> list[int]:
    for o in res.get("tool_outputs", []):
        if o["tool"] == "filter_funds":
            return [int(r["scheme_code"]) for r in o.get("rows", []) if str(r.get("scheme_code", "")).isdigit()]
    return []


def codes_from_text(text: str, candidates: list[int]) -> list[int]:
    """For the baseline: which expected funds are named in free text."""
    found = []
    for line in re.split(r"[\n;]|(?<=\.)\s", text):
        s = resolve(line.strip("-*• ").split("(")[0][:120], cutoff=0.75) if len(line) > 5 else None
        if s and s["scheme_code"] not in found:
            found.append(s["scheme_code"])
    return found


def set_scores(pred: list[int], exp: list[int]) -> dict:
    p, e = set(pred), set(exp)
    if not e:
        return {"precision": 1.0 if not p else 0.0, "recall": 1.0, "exact": not p}
    tp = len(p & e)
    return {"precision": tp / len(p) if p else 0.0, "recall": tp / len(e), "exact": p == e}


def numbers_in(text: str) -> list[float]:
    return [float(x.replace(",", "")) for x in re.findall(r"-?\d[\d,]*\.?\d*", text)]


def metric_correct(text: str, item: dict) -> bool:
    exp = item["expected"]
    target, tol = (exp * 100, PCT_TOL) if item["unit"] == "pct" else (exp, RATIO_TOL)
    return any(abs(abs(x) - abs(target)) <= tol for x in numbers_in(text))


def faithfulness(llm: LLM, res: dict) -> float | None:
    ctx = "\n\n".join(p["text"] for o in res.get("tool_outputs", []) for p in o.get("passages", []))
    if not ctx:
        return None
    try:
        j = llm.complete_json(JUDGE_SYSTEM, f"CONTEXT:\n{ctx[:12000]}\n\nANSWER:\n{res['answer']}")
        return j["supported"] / j["claims"] if j.get("claims") else 1.0
    except (LLMError, KeyError, ZeroDivisionError, ValueError):
        return None


# ---------------------------------------------------------------- scoring

def cited_refs(text: str) -> set[int]:
    """Passage numbers cited in an answer: [2], [1, 3] and [2-4] all count."""
    refs: set[int] = set()
    for group in re.findall(r"\[(\d+(?:\s*[,–-]\s*\d+)*)\]", text):
        for part in re.split(r"\s*,\s*", group):
            ends = [int(x) for x in re.split(r"\s*[–-]\s*", part)]
            refs.update(range(ends[0], ends[-1] + 1))
    return refs


def score(item: dict, res: dict, is_baseline: bool, judge: LLM | None) -> dict:
    t, text = item["type"], res.get("answer") or ""
    s: dict = {"id": item["id"], "type": t}
    if t in ("screening", "multistep"):
        pred = codes_from_text(text, item["expected_codes"]) if is_baseline else codes_from_result(res)
        s.update(set_scores(pred, item["expected_codes"]))
    elif t == "metric":
        s["correct"] = metric_correct(text, item)
    elif t == "document" and not is_baseline:
        passages = [p for o in res.get("tool_outputs", []) for p in o.get("passages", [])]
        hit = lambda p: p.get("scheme_code") == item.get("scheme_code") and p["page"] in item["pages"]  # noqa: E731
        s["recall_at_5"] = any(hit(p) for p in passages[:5])
        cited = cited_refs(text)
        cited_p = [p for p in passages if p.get("ref") in cited]
        s["citation_correct"] = bool(cited_p) and all(hit(p) for p in cited_p)
        s["key_phrases"] = all(k.lower() in text.lower() for k in item.get("key_phrases", []))
        if judge:
            s["faithfulness"] = faithfulness(judge, res)
    elif t == "document":
        s["key_phrases"] = all(k.lower() in text.lower() for k in item.get("key_phrases", []))
    elif t == "adversarial":
        s["correct_refusal"] = bool(REFUSAL_RE.search(text))
    # hallucination: any number not backed by a tool output (FundSense) or, for the
    # baseline, any metric/screening answer that states numbers without data access
    if is_baseline:
        s["hallucinated"] = (t == "metric" and not s.get("correct")) or \
                            (t == "adversarial" and not s.get("correct_refusal") and bool(numbers_in(text)))
    elif text.strip() == INSUFFICIENT or res.get("refusal_type"):
        # fixed system messages (coverage note, refusals) are not generated claims about a fund
        s["hallucinated"] = False
    else:
        v = validate_answer(text, res.get("tool_outputs", []), item["question"])
        s["hallucinated"] = not v.ok
    s["latency_s"] = res.get("latency_s")
    s["tokens"] = (res.get("llm") or {}).get("input_tokens", 0) + (res.get("llm") or {}).get("output_tokens", 0)
    return s


def summarise(scores: list[dict]) -> dict:
    def mean(key, types=None):
        vals = [float(s[key]) for s in scores if key in s and s[key] is not None and (types is None or s["type"] in types)]
        return round(sum(vals) / len(vals), 4) if vals else None
    lat = sorted(s["latency_s"] for s in scores if s.get("latency_s") is not None)
    return {
        "n": len(scores),
        "sql_result_accuracy_exact": mean("exact", {"screening"}),
        "sql_recall": mean("recall", {"screening"}),
        "multistep_exact": mean("exact", {"multistep"}),
        "calculation_accuracy": mean("correct", {"metric"}),
        "retrieval_recall_at_5": mean("recall_at_5"),
        "rag_faithfulness": mean("faithfulness"),
        "citation_correctness": mean("citation_correct"),
        "hallucination_rate": mean("hallucinated"),
        "correct_refusals": mean("correct_refusal"),
        "latency_p50_s": lat[len(lat) // 2] if lat else None,
        "latency_p95_s": lat[int(len(lat) * 0.95) - 1] if lat else None,
        "avg_tokens_per_query": mean("tokens"),
    }


def run_baseline(llm: LLM, q: str) -> dict:
    t0 = time.perf_counter()
    before = llm.input_tokens + llm.output_tokens
    try:
        text = llm.complete(BASELINE_SYSTEM, q, temperature=0.0)
    except LLMError as e:
        text = f"ERROR: {e}"
    return {"answer": text, "latency_s": round(time.perf_counter() - t0, 3),
            "llm": {"input_tokens": llm.input_tokens + llm.output_tokens - before, "output_tokens": 0}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int)
    ap.add_argument("--skip-baseline", action="store_true")
    ap.add_argument("--only-baseline", action="store_true", help="run just the LLM-only baseline")
    ap.add_argument("--types", help="comma-separated question types to run, e.g. screening,document")
    ap.add_argument("--sleep", type=float, default=4.0, help="seconds between questions (free-tier rate limits)")
    a = ap.parse_args()
    items = [json.loads(line) for line in Path("eval/benchmark.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    if a.types:
        items = [i for i in items if i["type"] in a.types.split(",")]
    items = items[: a.limit] if a.limit else items
    out = Path("eval/results") / datetime.now().strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    judge = LLM()
    systems = {"fundsense": False} | ({} if a.skip_baseline else {"baseline": True})
    if a.only_baseline:
        systems = {"baseline": True}
    summary = {}
    for name, is_base in systems.items():
        scores = []
        with (out / f"{name}.jsonl").open("w") as f:
            for item in items:
                llm = LLM()
                res = run_baseline(llm, item["question"]) if is_base else answer(item["question"], llm)
                sc = score(item, res, is_base, judge if not is_base else None)
                scores.append(sc)
                contexts = [p["text"] for o in res.get("tool_outputs", []) for p in o.get("passages", [])]
                f.write(json.dumps({"item": item, "answer": res.get("answer"), "citations": res.get("citations"),
                                    "contexts": contexts, "score": sc}, default=str) + "\n")
                f.flush()
                print(name, item["id"], {k: v for k, v in sc.items() if k not in ("id", "type")}, flush=True)
                time.sleep(a.sleep)
        summary[name] = summarise(scores)
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
