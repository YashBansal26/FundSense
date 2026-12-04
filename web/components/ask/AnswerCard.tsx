"use client";

import { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { AskResponse, Citation, ToolOutput } from "@/lib/api";

const TOOL_LABEL: Record<string, string> = {
  filter_funds: "SQL screen",
  get_metrics: "Metrics engine",
  get_rolling_returns: "Rolling returns",
  sip_backtest: "SIP backtest",
  get_overlap: "Portfolio overlap",
  search_docs: "Document search",
};

/** Turn "[3]" markers into links the renderer swaps for citation chips. */
function linkCitations(md: string, cites: Citation[]) {
  const refs = new Set(cites.map((c) => c.ref));
  return md.replace(/\[(\d{1,3})\](?!\()/g, (m, n) => (refs.has(Number(n)) ? `[${n}](#cite-${n})` : m));
}

export default function AnswerCard({ r }: { r: AskResponse }) {
  const [open, setOpen] = useState(false);
  const refused = !!r.refusal_type;
  const byRef = new Map(r.citations.map((c) => [c.ref, c]));
  const v = r.validation;
  const fallbackErr = (r.errors ?? []).find((e) => /fallback/.test(e));
  const llmDown = fallbackErr ? (/429|quota/i.test(fallbackErr) ? "API quota exceeded" : "provider error") : null;
  // de-duplicate sources that point at the same page
  const sources = r.citations.filter((c, i, a) => a.findIndex((o) => o.source_url === c.source_url && o.page === c.page) === i);

  return (
    <article className={`answer ${refused ? "refused" : ""}`}>
      {llmDown && (
        <div className="llm-note mono">
          The language model was unavailable ({llmDown}), so this answer was assembled from tool output only.
        </div>
      )}
      {refused && <div className="refusal-tag mono">Declined · {r.refusal_type?.replace(/_/g, " ")}</div>}
      <div className="md">
        <ReactMarkdown
          remarkPlugins={[remarkGfm]}
          components={{
            a: ({ href, children }) => {
              if (href?.startsWith("#cite-")) {
                const c = byRef.get(Number(href.slice(6)));
                if (c) return <CiteChip c={c} />;
              }
              return <a href={href} target="_blank" rel="noreferrer">{children}</a>;
            },
            table: ({ children }) => (
              <div className="tbl-wrap md-table"><table className="tbl">{children}</table></div>
            ),
          }}
        >
          {linkCitations(r.answer ?? "", r.citations)}
        </ReactMarkdown>
      </div>

      {sources.length > 0 && (
        <div className="sources">
          <div className="eyebrow">Sources</div>
          <ol>
            {sources.map((c) => (
              <li key={c.ref}>
                <a href={`${c.source_url}#page=${c.page}`} target="_blank" rel="noreferrer">
                  <span className="mono src-ref">[{c.ref}]</span> {c.citation}
                  {c.section && <span className="muted"> · {clean(c.section).slice(0, 60)}</span>}
                  <span className="src-arrow"> ↗</span>
                </a>
              </li>
            ))}
          </ol>
        </div>
      )}

      <footer className="proof">
        {v && (
          <span className={`stamp ${v.ok ? "ok" : "warn"}`} title={v.ok ? "Every number in the answer appears in a tool output" : "The draft failed the number check, so this is a tool-only answer"}>
            {v.ok ? `✓ ${v.checked} numbers verified` : "⚠ tool-only fallback"}
          </span>
        )}
        <span className="mono muted">{r.latency_s.toFixed(1)}s</span>
        <span className="mono muted">{r.llm.calls} LLM call{r.llm.calls === 1 ? "" : "s"} · {r.llm.model}</span>
        {r.tool_outputs.length > 0 && (
          <button className="chip" onClick={() => setOpen(!open)}>{open ? "Hide" : "Show"} the work</button>
        )}
      </footer>

      {open && <Work r={r} />}
    </article>
  );
}

function CiteChip({ c }: { c: Citation }) {
  return (
    <a className="cite" href={`${c.source_url}#page=${c.page}`} target="_blank" rel="noreferrer">
      {c.ref}
      <span className="cite-pop">
        <b>{c.citation}</b>
        {c.section && <span>{clean(c.section).slice(0, 90)}</span>}
        <span className="mono">open PDF at page {c.page} ↗</span>
      </span>
    </a>
  );
}

function Work({ r }: { r: AskResponse }) {
  const outputs = r.tool_outputs.filter((o) => o.tool !== "search_docs" || (o.passages?.length ?? 0) > 0);
  return (
    <div className="work">
      {r.trace && (
        <div className="trace">
          {r.trace.map((t, i) => (
            <span key={i} className="trace-step mono">
              {t.replace(/^tools:/, "tools: ").replace(/^plan:/, "plan: ").replace(/[[\]']/g, "")}
            </span>
          ))}
        </div>
      )}
      {outputs.map((o, i) => <ToolBlock key={i} o={o} />)}
    </div>
  );
}

function ToolBlock({ o }: { o: ToolOutput }) {
  const rows = (o.rows ?? []) as Record<string, unknown>[];
  const cols = rows.length ? Object.keys(rows[0]).filter((k) => k !== "scheme_code") : [];
  return (
    <section className="tool">
      <div className="tool-head">
        <span className="eyebrow"><b>{TOOL_LABEL[o.tool] ?? o.tool}</b></span>
        {o.row_count != null && <span className="mono muted">{o.row_count} rows</span>}
        {o.risk_free_rate && <span className="mono muted">risk-free {o.risk_free_rate}</span>}
        {o.query && <span className="mono muted">query: “{o.query}”</span>}
      </div>
      {o.sql && <pre className="sql">{o.sql}</pre>}
      {rows.length > 0 && (
        <div className="tbl-wrap" style={{ maxHeight: 320 }}>
          <table className="tbl">
            <thead><tr>{cols.map((c) => <th key={c}>{c.replace(/_/g, " ")}</th>)}</tr></thead>
            <tbody>
              {rows.map((row, i) => (
                <tr key={i}>{cols.map((c) => <td key={c} className={typeof row[c] === "string" && /^-?[\d.]+%?$/.test(String(row[c])) ? "num" : ""}>{String(row[c] ?? "")}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {o.passages?.map((p) => (
        <blockquote key={`${p.ref}-${p.page}`} className="passage">
          <div className="mono muted" style={{ fontSize: 11 }}>[{p.ref}] {p.fund_name} {p.doc_type}, p.{p.page}</div>
          {clean(p.text).slice(0, 420)}{p.text.length > 420 ? "…" : ""}
        </blockquote>
      ))}
    </section>
  );
}

// PDF text sometimes arrives with mis-decoded bullets and stray whitespace
function clean(s: string) {
  return s.replace(/â€¢|â—|ï‚·/g, "•").replace(/â€™/g, "’").replace(/â€“/g, "–").replace(/â€œ|â€\u009d/g, "\"").replace(/\s+/g, " ").trim();
}
