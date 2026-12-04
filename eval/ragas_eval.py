"""RAGAS scores for FundSense's answers to the 25 document (SID/KIM) questions.

    python -m eval.ragas_eval --run eval/results/<run with document answers> [--workers 2]

Reads <run>/fundsense.jsonl (written by eval.run_eval, which saves the retrieved passage texts as
``contexts``) and writes <run>/ragas.jsonl (per question) and <run>/ragas_summary.json.

- Judge LLM: by default the app's Gemini model (GEMINI_MODEL) through Gemini's OpenAI-compatible
  endpoint; ``--provider groq`` (GROQ_MODEL) or ``--provider ollama`` (local) are alternatives for when
  the Gemini free-tier daily quota is used up. Nothing is sent to OpenAI.
- Embeddings: BAAI/bge-small-en-v1.5 (the same model the app retrieves with), run locally.
- Reference answers are not written by hand or generated: each reference is the verbatim text of the
  ingested PDF page that eval/doc_questions.yaml labels as holding the answer, cut to the passage
  around the expected key phrases, headed by the fund name, document type and page.
- Each retrieved context is headed by its citation (fund, SID/KIM, page), as the answering LLM saw
  it; chunk text alone often omits the fund name, and the judge would then reject every claim.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
from pathlib import Path

os.environ.setdefault("RAGAS_DO_NOT_TRACK", "true")  # no usage telemetry

# judge providers, all reached through the OpenAI-compatible chat API (no OpenAI service involved)
JUDGE_URLS = {
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/",
    "groq": "https://api.groq.com/openai/v1",
    "ollama": "http://localhost:11434/v1",   # local model, no quota
}
REF_WINDOW = 600  # characters of page text kept around the first key phrase


def reference_for(item: dict) -> str | None:
    """Verbatim excerpt of the labelled page(s) around the expected key phrases."""
    from fundsense.db import connect_ro
    with connect_ro() as conn:
        rows = conn.execute(
            """SELECT d.fund_name, d.doc_type, c.page, c.text FROM chunks c JOIN documents d USING (document_id)
               WHERE d.scheme_code = %s AND d.doc_type = %s AND c.page = ANY(%s) ORDER BY c.page, c.chunk_id""",
            [item["scheme_code"], item["doc_type"], item["pages"]]).fetchall()
    if not rows:
        return None
    kps = [k.lower() for k in item.get("key_phrases", [])]
    best = max(rows, key=lambda r: sum(k in re.sub(r"\s+", " ", r["text"]).lower() for k in kps))
    head = f'{best["fund_name"]} {best["doc_type"]}, p.{best["page"]}: '
    text = re.sub(r"\s+", " ", best["text"]).strip()
    low = text.lower()
    hits = [low.find(k) for k in kps if k in low]
    if not hits:
        return head + text[: 2 * REF_WINDOW]
    start = max(0, min(hits) - REF_WINDOW // 2)
    return head + text[start: start + REF_WINDOW]


def build_judges(model: str | None, provider: str = "gemini"):
    import warnings

    from langchain_community.embeddings import HuggingFaceEmbeddings
    from langchain_openai import ChatOpenAI
    from ragas.embeddings import LangchainEmbeddingsWrapper
    from ragas.llms import LangchainLLMWrapper

    from fundsense.config import get_settings
    s = get_settings()
    key, default = {"gemini": (s.gemini_api_key, s.gemini_model), "groq": (s.groq_api_key, s.groq_model),
                    "ollama": ("ollama", "llama3.1:8b")}[provider]
    if not key:
        raise SystemExit(f"No API key configured for judge provider '{provider}'")
    model = model or default
    extra = {"reasoning_effort": "low"} if model.startswith("openai/gpt-oss") else {}  # keep reasoning tokens small
    chat = ChatOpenAI(model=model, api_key=key, base_url=JUDGE_URLS[provider],
                      temperature=0.0, max_retries=10, timeout=120, **extra)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # langchain-huggingface would add a dependency for the same model
        emb = HuggingFaceEmbeddings(model_name=s.embedding_model, encode_kwargs={"normalize_embeddings": True})
    return LangchainLLMWrapper(chat), LangchainEmbeddingsWrapper(emb), f"{provider}:{chat.model_name}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True, help="eval/results/<run> holding fundsense.jsonl with contexts")
    ap.add_argument("--workers", type=int, default=2, help="parallel judge calls (free-tier rate limits)")
    ap.add_argument("--provider", choices=sorted(JUDGE_URLS), default="gemini", help="judge LLM provider")
    ap.add_argument("--model", help="judge model; defaults to the provider's model in settings")
    ap.add_argument("--fill", action="store_true",
                    help="keep fully scored questions in <run>/ragas.jsonl and score only the rest (e.g. after a "
                         "provider's daily quota ran out); each row records which judge scored it")
    a = ap.parse_args()

    import ragas
    from ragas import EvaluationDataset, RunConfig, evaluate
    from ragas.metrics import Faithfulness, LLMContextPrecisionWithReference, LLMContextRecall, ResponseRelevancy

    run = Path(a.run)
    rows = [json.loads(line) for line in (run / "fundsense.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()]
    rows = [r for r in rows if r["item"]["type"] == "document"]
    if not rows or "contexts" not in rows[0]:
        raise SystemExit(f"{run} has no document answers with saved contexts; re-run eval.run_eval --types document")

    kept: dict[str, dict] = {}
    if a.fill and (run / "ragas.jsonl").exists():
        prev = json.loads((run / "ragas_summary.json").read_text(encoding="utf-8")) \
            if (run / "ragas_summary.json").exists() else {}
        prev_judge = prev.get("judge_model") or next(iter(prev.get("judges", {})), "unknown")
        for line in (run / "ragas.jsonl").read_text(encoding="utf-8").splitlines():
            q = json.loads(line)
            if all(v is not None for k, v in q.items() if k not in ("id", "judge")):
                kept[q["id"]] = {"judge": prev_judge} | q

    samples, ids, skipped = [], [], {}
    for r in rows:
        if r["item"]["id"] in kept:
            continue
        ref = reference_for(r["item"])
        if not r["contexts"]:
            skipped[r["item"]["id"]] = "no passages retrieved"
            continue
        if not ref:
            skipped[r["item"]["id"]] = "labelled page not found in ingested chunks"
            continue
        # citations and contexts are both in passage order (refs 1..n)
        heads = [f"[{c['ref']}] {c['citation']}\n" for c in r.get("citations") or []]
        contexts = [(heads[i] if i < len(heads) else "") + t for i, t in enumerate(r["contexts"])]
        samples.append({"user_input": r["item"]["question"], "response": r["answer"] or "",
                        "retrieved_contexts": contexts, "reference": ref})
        ids.append(r["item"]["id"])

    llm, emb, model_name = build_judges(a.model, a.provider)
    if not samples:
        raise SystemExit("nothing left to score")
    metrics = [Faithfulness(), ResponseRelevancy(strictness=1), LLMContextPrecisionWithReference(), LLMContextRecall()]
    result = evaluate(EvaluationDataset.from_list(samples), metrics=metrics, llm=llm, embeddings=emb,
                      run_config=RunConfig(max_workers=a.workers, timeout=180, max_retries=8, max_wait=60),
                      raise_exceptions=False, show_progress=True)
    df = result.to_pandas()
    cols = [c for c in df.columns if c not in ("user_input", "response", "retrieved_contexts", "reference")]

    new = {}
    for qid, (_, row) in zip(ids, df.iterrows()):
        new[qid] = {"id": qid, "judge": model_name,
                    **{c: (None if row[c] is None or (isinstance(row[c], float) and math.isnan(row[c]))
                           else round(float(row[c]), 4)) for c in cols}}
    per_q = [kept.get(q) or new[q] for q in (r["item"]["id"] for r in rows) if q in kept or q in new]
    unscored = dict(skipped)
    with (run / "ragas.jsonl").open("w", encoding="utf-8") as f:
        for q in per_q:
            missing = [c for c in cols if q.get(c) is None]
            if missing:
                unscored[q["id"]] = "judge returned no score for " + ", ".join(missing)
            f.write(json.dumps(q) + "\n")

    def mean(c):
        v = [q[c] for q in per_q if q.get(c) is not None]
        return round(sum(v) / len(v), 4) if v else None

    judges: dict[str, int] = {}
    for q in per_q:
        judges[q["judge"]] = judges.get(q["judge"], 0) + 1
    summary = {"ragas_version": ragas.__version__, "judges": judges,
               "embeddings": "BAAI/bge-small-en-v1.5", "n_questions": len(rows), "n_scored": len(per_q),
               **{c: mean(c) for c in cols}, "scored_per_metric": {c: sum(q.get(c) is not None for q in per_q)
                                                                  for c in cols},
               "unscored": unscored}
    (run / "ragas_summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
