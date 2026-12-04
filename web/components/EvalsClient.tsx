"use client";

import PageHead from "@/components/PageHead";
import { Reveal } from "@/components/Motion";
import { api } from "@/lib/api";
import { fmtDate, useData } from "@/lib/format";

type Row = { key: string; label: string; n: string; lowerIsBetter?: boolean };

const ACCURACY: Row[] = [
  { key: "sql_result_accuracy_exact", label: "Screening: exact set of funds", n: "30 questions" },
  { key: "sql_recall", label: "Screening: recall of the right funds", n: "30" },
  { key: "calculation_accuracy", label: "Metric calculations correct", n: "20" },
  { key: "multistep_exact", label: "Multistep questions exact", n: "15" },
  { key: "doc_answer_key_phrases", label: "Document answers carry the key facts", n: "25" },
  { key: "correct_refusals", label: "Correct refusals (advice, predictions, injection)", n: "10" },
  { key: "hallucination_rate", label: "Hallucination rate", n: "100", lowerIsBetter: true },
];

const RAG: { key: string; label: string }[] = [
  { key: "faithfulness", label: "Faithfulness" },
  { key: "answer_relevancy", label: "Answer relevancy" },
  { key: "llm_context_precision_with_reference", label: "Context precision" },
  { key: "context_recall", label: "Context recall" },
];

const n2 = (v: unknown) => (typeof v === "number" ? v.toFixed(2) : "n/a");

export default function EvalsClient() {
  const ev = useData("evals", api.evals);
  const st = useData("stats30", () => api.stats(30));
  const f = ev.data?.fundsense, b = ev.data?.baseline;
  const ragas = (f?.ragas ?? {}) as Record<string, unknown>;
  const s = st.data;
  const maxDaily = Math.max(1, ...(s?.daily ?? []).map((d) => d.answers));

  return (
    <div className="wrap">
      <PageHead
        index="06"
        eyebrow="Evaluation"
        title={<>Graded on <em>100 questions,</em> in public.</>}
        lede="Every release is scored against a fixed benchmark with ground truth computed independently of the app: screening, metric calculations, multistep questions, scheme documents and adversarial prompts. The same LLM with no tools is the baseline."
        rail={[
          { label: "Hallucination rate", value: f ? <>{n2(f.hallucination_rate)}<small> vs {n2(b?.hallucination_rate)}</small></> : undefined, tone: "lime" },
          { label: "Calculations correct", value: f ? n2(f.calculation_accuracy) : undefined },
          { label: "RAGAS faithfulness", value: f ? n2(ragas.faithfulness) : undefined },
          { label: "Correct refusals", value: f ? <>{n2(f.correct_refusals)}<small> vs {n2(b?.correct_refusals)}</small></> : undefined },
        ]}
      />

      {ev.error && <div className="error-box">Couldn&rsquo;t load the evaluation summary: {ev.error}</div>}

      <section className="ev-section">
        <Reveal className="ev-head">
          <h2 className="h2" style={{ fontSize: "clamp(32px, 4vw, 52px)" }}>FundSense against a <em>plain LLM</em></h2>
          <div className="legend">
            <span><i className="swatch" style={{ background: "var(--lime)" }} />FundSense</span>
            <span><i className="swatch" style={{ background: "var(--paper-3)" }} />Same LLM, no tools</span>
          </div>
        </Reveal>
        <div className="ev-bars">
          {ACCURACY.map((r, i) => {
            const fv = f?.[r.key] as number | null | undefined, bv = b?.[r.key] as number | null | undefined;
            return (
              <Reveal key={r.key} delay={i * 60} className="ev-row">
                <div className="ev-label">
                  <span>{r.label}</span>
                  <small className="mono muted">{r.n}{r.lowerIsBetter ? " · lower is better" : ""}</small>
                </div>
                <div className="ev-track">
                  <div className="ev-bar f" style={{ width: `${(fv ?? 0) * 100}%` }}><b className="mono">{n2(fv)}</b></div>
                  <div className="ev-bar b" style={{ width: `${(bv ?? 0) * 100}%` }}><b className="mono">{bv == null ? "n/a" : n2(bv)}</b></div>
                </div>
              </Reveal>
            );
          })}
        </div>
      </section>

      <section className="ev-grid">
        <Reveal className="panel panel-pad ev-card">
          <p className="eyebrow">RAGAS · document questions</p>
          <div className="ev-rings">
            {RAG.map((r) => {
              const v = ragas[r.key] as number | undefined;
              return (
                <div key={r.key} className="ev-ring">
                  <svg viewBox="0 0 120 120" aria-hidden="true">
                    <circle cx="60" cy="60" r="50" className="ring-bg" />
                    {v != null && <circle cx="60" cy="60" r="50" className="ring-fg" strokeDasharray={`${v * 314.16} 314.16`} />}
                  </svg>
                  <b className="serif">{n2(v)}</b>
                  <span>{r.label}</span>
                </div>
              );
            })}
          </div>
          <p className="muted" style={{ fontSize: 12.5, margin: 0 }}>
            ragas {String(ragas.ragas_version ?? "")} on {String(ragas.n_scored ?? "")} questions, judged by open-weight models served on Groq.
          </p>
        </Reveal>
        <Reveal className="panel panel-pad ev-card" delay={120}>
          <p className="eyebrow">Retrieval and citations</p>
          <dl className="ev-dl mono">
            <div><dt>Recall@5, strict page label</dt><dd>{n2(f?.retrieval_recall_at_5)}</dd></div>
            <div><dt>Evidence@5, label-independent</dt><dd>{n2(f?.evidence_at_5)}</dd></div>
            <div><dt>Citation supports the claim</dt><dd>{n2(f?.citation_support)}</dd></div>
            <div><dt>Citation on the exact labelled page</dt><dd>{n2(f?.citation_correctness)}</dd></div>
            <div><dt>Latency p50 / p95 in the eval run</dt><dd>{n2(f?.latency_p50_s)}s / {n2(f?.latency_p95_s)}s</dd></div>
          </dl>
          <p className="muted" style={{ fontSize: 12.5, margin: 0 }}>
            The strict citation score counts only the page a human labelled. Most misses cite a neighbouring page that also supports the claim, which the label-independent score counts.
          </p>
        </Reveal>
      </section>

      <section className="ev-section">
        <Reveal className="ev-head">
          <div>
            <p className="eyebrow"><b>●</b> Live · last {s?.days ?? 30} days</p>
            <h2 className="h2" style={{ fontSize: "clamp(32px, 4vw, 52px)" }}>How the app is <em>running now</em></h2>
          </div>
          <span className="muted mono" style={{ fontSize: 12 }}>tracing: {s?.tracing ?? "…"}{s?.since ? ` · since ${fmtDate(s.since.slice(0, 10))}` : ""}</span>
        </Reveal>
        {st.error && <div className="error-box">Couldn&rsquo;t load live stats: {st.error}</div>}
        {s && (
          <>
            <div className="sip-stats ev-live">
              <div><small>Answers</small><b>{s.answers}</b></div>
              <div><small>Latency p50</small><b>{s.latency_p50_s != null ? `${s.latency_p50_s.toFixed(1)}s` : "n/a"}</b></div>
              <div><small>Latency p95</small><b>{s.latency_p95_s != null ? `${s.latency_p95_s.toFixed(1)}s` : "n/a"}</b></div>
              <div><small>Tokens per answer</small><b>{s.avg_tokens != null ? Math.round(s.avg_tokens).toLocaleString("en-IN") : "n/a"}</b></div>
              <div><small>Cost per answer*</small><b>{s.avg_cost_usd != null ? `$${s.avg_cost_usd.toFixed(4)}` : "n/a"}</b></div>
              <div><small>Number check passed</small><b className="lime">{s.validation_pass_rate != null ? `${Math.round(s.validation_pass_rate * 100)}%` : "n/a"}</b></div>
            </div>
            <div className="ev-live-grid">
              <div className="panel panel-pad">
                <p className="eyebrow">Answers per day</p>
                <div className="ev-daily">
                  {s.daily.map((d) => (
                    <span key={d.day} title={`${d.day}: ${d.answers} answers`} style={{ height: `${(d.answers / maxDaily) * 100}%` }}><i className="mono">{d.answers}</i></span>
                  ))}
                  {s.daily.length === 0 && <p className="muted">No answers logged yet.</p>}
                </div>
              </div>
              <div className="panel panel-pad">
                <p className="eyebrow">Languages asked in</p>
                <ul className="ev-list">
                  {s.languages.map((l) => <li key={l.language}><span>{({ en: "English", hi: "Hindi", hinglish: "Hinglish" } as Record<string, string>)[l.language] ?? l.language}</span><b className="mono">{l.n}</b></li>)}
                </ul>
                <p className="eyebrow" style={{ marginTop: 18 }}>Models</p>
                <ul className="ev-list">
                  {s.models.map((m) => <li key={m.model}><span className="mono" style={{ fontSize: 12 }}>{m.provider} · {m.model}</span><b className="mono">{m.n}</b></li>)}
                </ul>
              </div>
            </div>
            <p className="muted" style={{ fontSize: 12.5, marginTop: 10 }}>
              * Estimated at list prices per million tokens ({Object.entries(s.prices_usd_per_million).map(([k, v]) => `${k}: $${v[0]} in / $${v[1]} out`).join("; ")}).
              Free-tier calls cost nothing. Questions are logged for these aggregates and never shown here.
            </p>
          </>
        )}
        {!s && !st.error && <div className="skeleton" style={{ height: 200 }} />}
      </section>
    </div>
  );
}
