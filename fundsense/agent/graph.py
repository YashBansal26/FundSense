"""LangGraph workflow: precheck -> plan -> tools -> compose -> validate -> answer."""
from __future__ import annotations

import json
import re
import time
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from fundsense.agent import language
from fundsense.agent.llm import LLM, LLMError
from fundsense.agent.prompts import COMPOSER_SYSTEM, INSUFFICIENT, PLANNER_SYSTEM
from fundsense.agent.safety import precheck
from fundsense.agent.validator import validate_answer
from fundsense.rag.injection import wrap_untrusted
from fundsense.tools.docs_tool import search_docs
from fundsense.tools.metrics_tool import get_metrics
from fundsense.tools.rolling_tool import get_rolling_returns
from fundsense.tools.sip_tool import run_sip
from fundsense.tools.overlap_tool import get_overlap
from fundsense.tools.sql_tool import filter_funds

MAX_FUNDS_FOR_FOLLOWUP = 10


class State(TypedDict, total=False):
    question: str
    question_en: str
    language: str
    refusal: str | None
    refusal_type: str | None
    plan: dict
    tool_outputs: list[dict]
    citations: list[dict]
    draft: str
    validation: dict
    answer: str
    attempts: int
    errors: list[str]
    trace: list[str]


# ---------------------------------------------------------------- planning
def heuristic_plan(q: str) -> dict:
    """Keyword fallback used when the LLM is unavailable."""
    low = q.lower()
    intents = []
    if re.search(r"\b(which|list|show|find|funds? with|top|lowest|highest|under|below|above)\b", low):
        intents.append("screening")
    if re.search(r"\b(cagr|sharpe|sortino|drawdown|volatility|alpha|beta|tracking error|return|compare)\b", low):
        intents.append("metrics")
    if re.search(r"\b(rolling|consisten\w*)\b", low):
        intents.append("rolling")
    if re.search(r"\b(overlap\w*|common (stocks?|holdings?)|holdings?|portfolio of|stocks? (in|held))\b", low):
        intents.append("overlap")
    sip = None
    if re.search(r"\bsips?\b|systematic investment|monthly investment", low):
        intents.append("sip")
        amt = re.search(r"(?:₹|rs\.?|inr)\s*([\d,]+)|([\d,]+)\s*(?:rupees|rs\b)", low)
        yr = re.search(r"\b(?:since|from)\s+(?:\w+\s+)?(20\d\d)\b", low)
        sip = {"amount": float((amt.group(1) or amt.group(2)).replace(",", "")) if amt else None,
               "start_date": f"{yr.group(1)}-01-01" if yr else None, "end_date": None, "day": 1}
    if re.search(r"\b(objective|strategy|risk factor|manager|exit load|sid|kim|document|asset allocation|invest in)\b", low):
        intents.append("documents")
    periods = sorted({int(n) for n in re.findall(r"\b([135])[ -]?(?:y|yr|year)", low)}) or [3]
    return {"intents": intents or ["screening"], "funds": [], "periods": periods, "benchmark": None,
            "screening_question": q, "doc_query": q, "sip": sip, "docs_for_screened_funds": "exit load" in low,
            "out_of_scope": False}


def node_precheck(state: State) -> State:
    chat = language.small_talk(state["question"])
    if chat:      # "namaste", "thanks": a friendly reply with example questions, no tools and no refusal badge
        kind, lang = chat
        return {"language": lang, "refusal": language.SMALL_TALK_REPLIES[kind][lang], "refusal_type": None,
                "trace": state.get("trace", []) + [f"precheck:{lang}", f"small_talk:{kind}"]}
    lang = language.detect(state["question"])
    hit = precheck(state["question"])
    trace = state.get("trace", []) + [f"precheck:{lang}"]
    if hit:
        return {"language": lang, "refusal_type": hit[0], "refusal": language.localized(hit[0], lang, hit[1]), "trace": trace}
    return {"language": lang, "question_en": state["question"], "refusal": None, "trace": trace}


def make_nodes(llm: LLM):
    def node_translate(state: State) -> State:
        """Hindi / Hinglish questions are planned and answered by the tools in English."""
        q, lang = state["question"], state.get("language", "en")
        errors = list(state.get("errors", []))
        if lang == "en":
            return {"question_en": q}
        try:
            q_en = language.normalize_digits(llm.complete(language.TRANSLATE_SYSTEM, q).strip().strip('"'))
        except LLMError as e:
            errors.append(f"translate fallback: {e}")
            q_en = language.normalize_digits(q)
        hit = precheck(q_en)
        trace = state.get("trace", []) + ["translate"]
        if hit:
            return {"question_en": q_en, "refusal_type": hit[0], "refusal": language.localized(hit[0], lang, hit[1]),
                    "errors": errors, "trace": trace}
        return {"question_en": q_en, "errors": errors, "trace": trace}

    def node_plan(state: State) -> State:
        q = state.get("question_en") or state["question"]
        errors = list(state.get("errors", []))
        try:
            plan = llm.complete_json(PLANNER_SYSTEM, f"Question: {q}")
        except (LLMError, json.JSONDecodeError) as e:
            plan = heuristic_plan(q)
            errors.append(f"planner fallback: {e}")
        plan.setdefault("intents", [])
        plan["periods"] = [p for p in plan.get("periods") or [3] if p in (1, 3, 5)] or [3]
        return {"plan": plan, "errors": errors, "trace": state.get("trace", []) + [f"plan:{plan.get('intents')}"]}

    def node_tools(state: State) -> State:
        plan, q = state["plan"], state.get("question_en") or state["question"]
        outputs: list[dict] = []
        errors = list(state.get("errors", []))
        screened_names: list[str] = []
        # a fund-level intent with no fund named means the user wants a screen ("which funds ...")
        if not plan.get("funds") and "screening" not in plan["intents"] and set(plan["intents"]) & {"rolling", "sip", "overlap"}:
            plan["intents"] = ["screening", *plan["intents"]]
            plan["screening_question"] = plan.get("screening_question") or q
        if "screening" in plan["intents"]:
            try:
                res = filter_funds(plan.get("screening_question") or q, llm)
                outputs.append(res)
                screened_names = [str(r["scheme_code"]) for r in res.get("raw_rows", []) if "scheme_code" in r]
            except Exception as e:  # tool failures become "insufficient data", never guesses
                errors.append(f"filter_funds: {e}")
        if "metrics" in plan["intents"]:
            funds = plan.get("funds") or screened_names[:MAX_FUNDS_FOR_FOLLOWUP]
            if funds:
                try:
                    outputs.append(get_metrics(funds, plan["periods"], plan.get("benchmark")))
                except Exception as e:
                    errors.append(f"get_metrics: {e}")
        named = plan.get("funds") or screened_names[:MAX_FUNDS_FOR_FOLLOWUP]
        if "rolling" in plan["intents"] and named:
            try:
                outputs.append(get_rolling_returns(named, plan["periods"]))
            except Exception as e:
                errors.append(f"get_rolling_returns: {e}")
        if "sip" in plan["intents"] and named:
            sp = plan.get("sip") or {}
            try:
                outputs.append(run_sip(named[:5], sp.get("amount"), sp.get("start_date"), sp.get("end_date"),
                                       int(sp.get("day") or 1)))
            except Exception as e:
                errors.append(f"sip_backtest: {e}")
        if "overlap" in plan["intents"] and plan.get("funds"):     # "which funds hold X" is answered by screening
            try:
                outputs.append(get_overlap(plan["funds"][:5]))
            except Exception as e:
                errors.append(f"get_overlap: {e}")
        if "documents" in plan["intents"]:
            query = plan.get("doc_query") or q
            try:
                if plan.get("docs_for_screened_funds") and screened_names:
                    for code in screened_names[:MAX_FUNDS_FOR_FOLLOWUP]:
                        outputs.append(search_docs(query, [code], k=2))
                else:
                    outputs.append(search_docs(query, plan.get("funds") or None, k=5))
            except Exception as e:
                errors.append(f"search_docs: {e}")
        # number the passages for citation
        citations, n = [], 0
        for o in outputs:
            for p in o.get("passages", []):
                n += 1
                p["ref"] = n
                citations.append({"ref": n, "citation": p["citation"], "source_url": p["source_url"],
                                  "page": p["page"], "section": p.get("section")})
        return {"tool_outputs": outputs, "citations": citations, "errors": errors,
                "trace": state.get("trace", []) + [f"tools:{[o['tool'] for o in outputs]}"]}

    def node_compose(state: State) -> State:
        attempts = state.get("attempts", 0) + 1
        context = render_tool_outputs(state["tool_outputs"])
        user = f"QUESTION: {state['question']}\n\nTOOL OUTPUTS:\n{context}"
        if state.get("validation") and not state["validation"]["ok"]:
            user += ("\n\nYour previous draft contained numbers that are not in the tool outputs: "
                     f"{state['validation']['unsupported']}. Rewrite it using only tool-output numbers.")
        errors = list(state.get("errors", []))
        try:
            draft = language.normalize_digits(llm.complete(COMPOSER_SYSTEM, user, temperature=0.1))
        except LLMError as e:
            draft = deterministic_answer(state)
            errors.append(f"composer fallback: {e}")
        return {"draft": draft, "attempts": attempts, "errors": errors, "trace": state.get("trace", []) + [f"compose#{attempts}"]}

    return node_translate, node_plan, node_tools, node_compose


def has_data(state: State) -> bool:
    for o in state.get("tool_outputs", []):
        if o.get("rows") and any(not r.get("insufficient_data") for r in o["rows"]):
            return True
        if o.get("passages") or o.get("top_holdings"):
            return True
    return False


def node_validate(state: State) -> State:
    v = validate_answer(state["draft"], state["tool_outputs"],
                        state["question"] + " " + (state.get("question_en") or ""))
    return {"validation": {"ok": v.ok, "unsupported": v.unsupported, "checked": v.checked},
            "trace": state.get("trace", []) + [f"validate:{'ok' if v.ok else v.unsupported}"]}


def node_finalize(state: State) -> State:
    if state.get("refusal"):
        return {"answer": state["refusal"]}
    lang = state.get("language", "en")
    if state.get("plan", {}).get("out_of_scope"):
        return {"answer": language.localized("out_of_scope", lang, "I can only help with questions about Indian mutual funds.")}
    if not has_data(state):
        return {"answer": language.localized("insufficient", lang, INSUFFICIENT)}
    if state.get("validation", {}).get("ok"):
        return {"answer": state["draft"]}
    # two failed drafts: fall back to a deterministic, tool-only answer
    return {"answer": deterministic_answer(state)}


# ---------------------------------------------------------------- rendering
def render_tool_outputs(outputs: list[dict]) -> str:
    parts = []
    for o in outputs:
        if o["tool"] == "search_docs":
            for p in o.get("passages", []):
                parts.append(f"[{p['ref']}] {p['citation']} (section: {p.get('section') or 'n/a'})\n"
                             + wrap_untrusted(p["citation"], p["text"]))
        else:
            clean = {k: v for k, v in o.items() if k != "raw_rows"}
            parts.append(json.dumps(clean, default=str, ensure_ascii=False, indent=1))
    return "\n\n".join(parts) if parts else "(no tool output)"


def _md_table(rows: list[dict], cols: list[str]) -> str:
    cols = [c for c in cols if any(c in r for r in rows)]
    if not rows or not cols:
        return ""
    head = "| " + " | ".join(cols) + " |\n|" + "---|" * len(cols) + "\n"
    return head + "\n".join("| " + " | ".join(str(r.get(c, "")) for c in cols) + " |" for r in rows)


def deterministic_answer(state: State) -> str:
    out = []
    for o in state.get("tool_outputs", []):
        if o["tool"] == "filter_funds" and o.get("rows"):
            cols = [k for k in o["rows"][0].keys() if k != "scheme_code"]
            out.append(f"**Funds matching your criteria ({o['row_count']}):**\n\n" + _md_table(o["rows"], cols))
        elif o["tool"] == "get_metrics" and o.get("rows"):
            cols = ["scheme_name", "period_years", "cagr", "benchmark_cagr", "outperformance", "volatility",
                    "sharpe", "sortino", "max_drawdown", "alpha", "beta", "tracking_error"]
            out.append("**Metrics** (risk-free rate " + o["risk_free_rate"] + "):\n\n" + _md_table(o["rows"], cols))
        elif o["tool"] == "get_rolling_returns" and o.get("rows"):
            cols = ["scheme_name", "window_years", "observations", "first_end_date", "last_end_date", "min_return",
                    "median_return", "max_return", "pct_positive", "pct_beat_benchmark", "benchmark"]
            out.append("**Rolling returns:**\n\n" + _md_table(o["rows"], cols))
        elif o["tool"] == "sip_backtest" and o.get("rows"):
            cols = ["scheme_name", "amount", "start_date", "end_date", "installments", "invested", "value", "xirr",
                    "benchmark", "benchmark_value", "benchmark_xirr"]
            out.append("**SIP backtest:**\n\n" + _md_table(o["rows"], cols))
        elif o["tool"] == "get_overlap" and (o.get("rows") or o.get("top_holdings")):
            if o.get("rows"):
                out.append("**Portfolio overlap:**\n\n" + _md_table(o["rows"], ["fund_a", "fund_b", "overlap", "common_stocks",
                                                                                 "stocks_a", "stocks_b", "as_of_a"]))
            if o.get("common_stocks"):
                out.append("**Largest common stocks:**\n\n" + _md_table(o["common_stocks"], ["fund_a", "fund_b", "stock", "weight_a", "weight_b"]))
            if o.get("top_holdings"):
                out.append("**Top holdings:**\n\n" + _md_table(o["top_holdings"], ["scheme_name", "stock", "industry", "weight", "as_of"]))
        elif o["tool"] == "search_docs":
            for p in o.get("passages", []):
                out.append(f"> {p['text'][:400]}… [{p['ref']}]")
    return "\n\n".join(out) if out else INSUFFICIENT


# ---------------------------------------------------------------- graph
def build_graph(llm: LLM | None = None):
    llm = llm or LLM()
    node_translate, node_plan, node_tools, node_compose = make_nodes(llm)
    g = StateGraph(State)
    g.add_node("precheck", node_precheck)
    g.add_node("translate", node_translate)
    g.add_node("plan", node_plan)
    g.add_node("tools", node_tools)
    g.add_node("compose", node_compose)
    g.add_node("validate", node_validate)
    g.add_node("finalize", node_finalize)
    g.set_entry_point("precheck")
    g.add_conditional_edges("precheck", lambda s: "finalize" if s.get("refusal") else "translate")
    g.add_conditional_edges("translate", lambda s: "finalize" if s.get("refusal") else "plan")
    g.add_conditional_edges("plan", lambda s: "finalize" if s["plan"].get("out_of_scope") else "tools")
    g.add_conditional_edges("tools", lambda s: "compose" if has_data(s) else "finalize")
    g.add_edge("compose", "validate")
    g.add_conditional_edges(
        "validate",
        lambda s: "finalize" if s["validation"]["ok"] or s.get("attempts", 0) >= 2 else "compose",
    )
    g.add_edge("finalize", END)
    return g.compile()


def answer(question: str, llm: LLM | None = None) -> dict[str, Any]:
    from fundsense import observability as obs
    llm = llm or LLM()
    t0, t0_ns = time.perf_counter(), time.time_ns()
    state = build_graph(llm).invoke({"question": question, "trace": [], "errors": []})
    result = {
        "question": question,
        "language": state.get("language", "en"),
        "question_en": state.get("question_en"),
        "answer": state.get("answer"),
        "refusal_type": state.get("refusal_type"),
        "plan": state.get("plan"),
        "citations": state.get("citations", []),
        "tool_outputs": [{k: v for k, v in o.items() if k != "raw_rows"} for o in state.get("tool_outputs", [])],
        "validation": state.get("validation"),
        "trace": state.get("trace"),
        "errors": state.get("errors"),
        "latency_s": round(time.perf_counter() - t0, 3),
        "llm": {"provider": llm.provider, "model": llm.model, "calls": llm.calls,
                "input_tokens": llm.input_tokens, "output_tokens": llm.output_tokens},
    }
    result["cost_usd"] = obs.cost_usd(llm.model, llm.input_tokens, llm.output_tokens) if llm.calls else 0.0
    result["trace_id"] = obs.new_trace_id() if obs.langfuse_enabled() else None
    if result["trace_id"]:
        obs.send_trace(obs.build_otlp(result, llm.records, result["trace_id"], t0_ns, time.time_ns()))
    return result
