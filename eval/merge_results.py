"""Merges a full first-pass run with a partial re-run into one 100-question summary.

    python -m eval.merge_results --base eval/results/<full run> --rerun eval/results/<partial run> \
        [--rerun ...] --out eval/results/final

Re-run answers replace first-pass answers question by question (later --rerun wins). First-pass
answers that were not re-run keep their saved scores, except that the fixed insufficient-data
message is re-scored as not a hallucination (it is a fixed system message, not a claim). Only
FundSense answers are replaced; the baseline is taken from the base run as is.

It also adds two label-independent document metrics for FundSense, because a fact such as an exit
load or benchmark is usually printed on several pages of the SID and KIM while the benchmark names
one page: ``evidence_at_5`` (a top-5 passage's page contains every key phrase of the expected answer)
and ``citation_support`` (every page the answer cites contains every key phrase). Both are checked
against the ingested page text in Postgres, so they need the database.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from eval.run_eval import cited_refs, summarise
from fundsense.agent.prompts import INSUFFICIENT


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).lower()


def page_texts() -> dict[tuple[str, int], str]:
    from fundsense.db import connect_ro
    with connect_ro() as conn:
        rows = conn.execute("""SELECT d.source_url, c.page, string_agg(c.text, ' ') AS t
                               FROM chunks c JOIN documents d USING (document_id) GROUP BY 1, 2""").fetchall()
    return {(r["source_url"], r["page"]): _norm(r["t"]) for r in rows}


def add_evidence(r: dict, pages: dict) -> None:
    item, s = r["item"], r["score"]
    kps = [_norm(k) for k in item.get("key_phrases", [])]
    cits = r.get("citations") or []
    has = lambda c: all(k in pages.get((c["source_url"], c["page"]), "") for k in kps)  # noqa: E731
    cited = [c for c in cits if c["ref"] in cited_refs(r.get("answer") or "")]
    s["evidence_at_5"] = any(has(c) for c in cits[:5])
    s["citation_support"] = bool(cited) and all(has(c) for c in cited)


def load(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return {r["item"]["id"]: r for r in rows}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--rerun", action="append", default=[])
    ap.add_argument("--out", required=True)
    ap.add_argument("--ragas", help="run directory holding ragas_summary.json from eval.ragas_eval")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    summary, sources = {}, {}
    pages = page_texts()
    for name in ("fundsense", "baseline"):
        rows = load(Path(a.base) / f"{name}.jsonl")
        src = {k: a.base for k in rows}
        if name == "fundsense":
            for rr in a.rerun:
                for k, r in load(Path(rr) / f"{name}.jsonl").items():
                    rows[k], src[k] = r, rr
            for k, r in rows.items():
                if src[k] == a.base and (r.get("answer") or "").strip() == INSUFFICIENT:
                    r["score"]["hallucinated"] = False
                if r["item"]["type"] == "document" and r.get("citations") is not None:
                    add_evidence(r, pages)
        with (out / f"{name}.jsonl").open("w", encoding="utf-8") as f:
            for r in rows.values():
                f.write(json.dumps(r, default=str) + "\n")
        scores = [r["score"] for r in rows.values()]
        summary[name] = summarise(scores)
        for key in ("key_phrases", "evidence_at_5", "citation_support"):
            vals = [float(x[key]) for x in scores if key in x]
            if vals:
                summary[name]["doc_answer_key_phrases" if key == "key_phrases" else key] = round(sum(vals) / len(vals), 4)
        sources[name] = {Path(s).name: sum(1 for v in src.values() if v == s) for s in set(src.values())}
    if a.ragas:
        rs = json.loads((Path(a.ragas) / "ragas_summary.json").read_text(encoding="utf-8"))
        summary["fundsense"]["ragas"] = rs | {"run": Path(a.ragas).name}
    summary["sources"] = sources
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
