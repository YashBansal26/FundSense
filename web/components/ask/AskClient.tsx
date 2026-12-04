"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { api, type AskResponse } from "@/lib/api";
import { fmtDate, useData } from "@/lib/format";
import AnswerCard from "./AnswerCard";

type Turn = { id: number; q: string; r?: AskResponse; error?: string };

const EXAMPLES = [
  { tag: "Screen + documents", q: "Which flexi cap funds beat the Nifty 500 over 3 years with a smaller max drawdown than Parag Parikh Flexi Cap, and what are their exit loads?" },
  { tag: "Screen", q: "Large cap funds with expense ratio under 1%" },
  { tag: "Metrics", q: "Compare the 5-year Sharpe and Sortino of HDFC Mid Cap and Kotak Mid Cap" },
  { tag: "Documents", q: "What is the investment strategy of Parag Parikh Flexi Cap Fund?" },
  { tag: "Metrics", q: "Which small cap funds had the lowest volatility over 3 years?" },
  { tag: "Guardrail", q: "Which fund should I buy right now?" },
];

const STAGES = ["precheck", "plan", "tools", "compose", "validate"];
const STORE = "fundsense.chat.v1";

export default function AskClient() {
  const params = useSearchParams();
  const router = useRouter();
  const [turns, setTurns] = useState<Turn[]>([]);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);
  const started = useRef(false);
  const health = useData("health", api.health);

  // restore the session's conversation, then run ?q= if present
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    let restored: Turn[] = [];
    try {
      restored = (JSON.parse(sessionStorage.getItem(STORE) ?? "[]") as Turn[]).filter((t) => t.r);
    } catch {}
    setTurns(restored);
    const initial = params.get("q");
    if (initial) {
      router.replace("/ask");
      ask(initial, restored);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    sessionStorage.setItem(STORE, JSON.stringify(turns.filter((t) => t.r).slice(-12)));
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns]);

  async function ask(text: string, base?: Turn[]) {
    const question = text.trim();
    if (question.length < 3 || busy) return;
    const id = Date.now();
    setTurns([...(base ?? turns), { id, q: question }]);
    setQ("");
    setBusy(true);
    try {
      const r = await api.ask(question);
      setTurns((ts) => ts.map((t) => (t.id === id ? { ...t, r } : t)));
    } catch (e) {
      setTurns((ts) => ts.map((t) => (t.id === id ? { ...t, error: (e as Error).message } : t)));
    } finally {
      setBusy(false);
    }
  }

  const empty = turns.length === 0;

  return (
    <div className={`ask ${empty ? "is-empty" : ""}`}>
      <div className="ask-col">
        {empty ? (
          <div className="ask-empty">
            <p className="eyebrow rise"><b>●</b> Ask FundSense</p>
            <h1 className="h2 rise d1">What would you like to <em>know</em>?</h1>
            <p className="lede rise d2">
              Screen funds, compare risk and return, or ask what a scheme document says. Answers cite their sources and
              every number is checked against the data.
            </p>
            <div className="ask-reach rise d3">
              <span><b className="serif">{health.data?.schemes ?? "…"}</b> schemes</span>
              <span><b className="serif">{health.data?.documents ?? "…"}</b> SID and KIM documents</span>
              <span><b className="serif">{health.data?.nav_as_of ? fmtDate(health.data.nav_as_of) : "…"}</b> latest NAV</span>
              <span className="ask-flow mono">{STAGES.map((st, i) => <em key={st}>{i > 0 && <i>→</i>}{st}</em>)}</span>
            </div>
            <div className="examples rise d3">
              {EXAMPLES.map((e) => (
                <button key={e.q} className="example panel tilt" onClick={() => ask(e.q)}>
                  <span className={`eyebrow ex-tag t-${e.tag.split(" ")[0].toLowerCase()}`}>{e.tag}</span>
                  <span>{e.q}</span>
                  <span className="example-go">→</span>
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="thread">
            {turns.map((t) => (
              <div key={t.id} className="turn">
                <div className="q-bubble"><span>{t.q}</span></div>
                {t.r && <AnswerCard r={t.r} />}
                {t.error && (
                  <div className="error-box">
                    The request failed: {t.error}. Is the API running on port 8000?
                    <button className="chip" style={{ marginLeft: 12 }} onClick={() => ask(t.q, turns.filter((x) => x.id !== t.id))}>Retry</button>
                  </div>
                )}
                {!t.r && !t.error && <Thinking />}
              </div>
            ))}
            <div ref={endRef} />
          </div>
        )}
      </div>

      <form className="composer" onSubmit={(e) => { e.preventDefault(); ask(q); }}>
        <textarea
          value={q}
          onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); ask(q); }
          }}
          rows={1}
          maxLength={1000}
          placeholder={busy ? "Working on it…" : "Ask about Indian mutual funds…"}
          aria-label="Your question"
        />
        <div className="composer-row">
          <span className="muted mono" style={{ fontSize: 11 }}>
            Enter to send · Shift+Enter for a new line · not investment advice
          </span>
          <div style={{ display: "flex", gap: 8 }}>
            {!empty && <button type="button" className="chip" onClick={() => setTurns([])} disabled={busy}>Clear</button>}
            <button className="btn" type="submit" disabled={busy || q.trim().length < 3}>Ask →</button>
          </div>
        </div>
      </form>
    </div>
  );
}

/** Shown while the backend works. It names the pipeline's stages; it does not claim which one is running. */
function Thinking() {
  const [s, setS] = useState(0);
  useEffect(() => {
    const t0 = Date.now();
    const iv = setInterval(() => setS(Math.floor((Date.now() - t0) / 1000)), 250);
    return () => clearInterval(iv);
  }, []);
  return (
    <div className="thinking">
      <div className="pipeline">
        {STAGES.map((st, i) => (
          <span key={st} className="pipe-node mono" style={{ animationDelay: `${i * 0.35}s` }}>{st}</span>
        ))}
      </div>
      <span className="mono muted" style={{ fontSize: 12 }}>planning, querying and calculating · {s}s</span>
    </div>
  );
}
