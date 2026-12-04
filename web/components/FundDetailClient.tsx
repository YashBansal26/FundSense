"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import LineChart, { type Series } from "@/components/charts/LineChart";
import { api } from "@/lib/api";
import { fmtDate, inr, pct, shortAmc, shortName, useData } from "@/lib/format";

const TILES: { key: string; label: string; tone?: boolean }[] = [
  { key: "cagr", label: "CAGR" },
  { key: "outperformance", label: "vs benchmark", tone: true },
  { key: "volatility", label: "Volatility" },
  { key: "sharpe", label: "Sharpe" },
  { key: "sortino", label: "Sortino" },
  { key: "max_drawdown", label: "Max drawdown" },
  { key: "alpha", label: "Alpha", tone: true },
  { key: "beta", label: "Beta" },
];

export default function FundDetailClient({ code }: { code: number }) {
  const fund = useData(`fund${code}`, () => api.fund(code));
  const [years, setYears] = useState(3);
  const nav = useData(`nav${code}:${years}`, () => api.nav(code, years));
  const benchName = fund.data?.benchmark;
  const bench = useData(benchName ? `b${benchName}:${years}` : null, () => api.benchmark(benchName!, years));

  useEffect(() => {
    if (fund.data) document.title = `${shortName(fund.data.scheme_name)} · FundSense`;
  }, [fund.data]);

  if (fund.error) return <div className="wrap" style={{ paddingTop: 80 }}><div className="error-box">Couldn&rsquo;t load this fund: {fund.error}</div></div>;
  const f = fund.data;
  const m = f?.metrics.find((x) => x.raw.period_years === years);
  const periods = f?.metrics.map((x) => Number(x.raw.period_years)) ?? [];

  const series: Series[] = [];
  if (nav.data && f) series.push({ id: "f", name: shortName(f.scheme_name), color: "#338ced", points: nav.data.dates.map((d, i) => ({ d: new Date(d), v: (nav.data!.nav[i] / nav.data!.nav[0]) * 10000 })) });
  if (bench.data) series.push({ id: "b", name: `${bench.data.index_name} TRI`, color: "#8a8778", dashed: true, points: bench.data.dates.map((d, i) => ({ d: new Date(d), v: (bench.data!.value[i] / bench.data!.value[0]) * 10000 })) });
  const dd: Series[] = nav.data ? [{ id: "dd", name: "Drawdown", color: "#ff8a6b", fill: true, points: nav.data.dates.map((d, i) => ({ d: new Date(d), v: nav.data!.drawdown[i] })) }] : [];

  const name = f ? shortName(f.scheme_name) : "";
  const asks = f ? [
    `What is the investment strategy of ${name}?`,
    `What is the exit load of ${name}?`,
    `What are the main risk factors of ${name}?`,
  ] : [];

  return (
    <div className="wrap">
      <header className="fund-head">
        <Link href="/funds" className="muted mono" style={{ fontSize: 12 }}>← all funds</Link>
        <p className="eyebrow" style={{ marginTop: 26 }}><b>●</b> {f?.category ?? "…"} · {f ? shortAmc(f.amc) : ""}</p>
        <h1 className="fund-title serif rise">{f ? name : <span className="skeleton" style={{ display: "inline-block", width: 520, height: 70 }} />}</h1>
        {f && (
          <div className="fund-facts mono rise d1">
            <span><small>NAV</small>₹{f.nav?.toFixed(4) ?? "n/a"} <em className="muted">{fmtDate(f.nav_date)}</em></span>
            <span><small>Expense ratio</small>{f.ter != null ? `${f.ter.toFixed(2)}%` : "n/a"} <em className="muted">{f.ter_month ? new Date(f.ter_month).toLocaleDateString("en-IN", { month: "short", year: "numeric" }) : ""}</em></span>
            <span><small>Benchmark</small>{f.benchmark ?? "n/a"} TRI</span>
            <span><small>Plan</small>{f.plan} · {f.option}</span>
            <span><small>ISIN</small>{f.isin ?? "n/a"}</span>
            <span><small>AMFI code</small>{f.scheme_code}</span>
          </div>
        )}
        {f && (
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap", marginTop: 22 }}>
            <Link className="btn" href={`/compare?f=${f.scheme_code}`}>Compare with others →</Link>
            <Link className="btn ghost" href={`/ask?q=${encodeURIComponent(`Compare the 3-year and 5-year Sharpe, Sortino and max drawdown of ${name}`)}`}>Ask about it</Link>
          </div>
        )}
      </header>

      <div className="fund-period">
        <div className="seg" role="group" aria-label="Period">
          {[1, 3, 5].map((y) => <button key={y} className={y === years ? "on" : ""} onClick={() => setYears(y)} disabled={!!f && !periods.includes(y)}>{y}Y</button>)}
        </div>
        {m && <span className="muted mono" style={{ fontSize: 12 }}>as of {fmtDate(String(m.raw.as_of))} · risk-free {String(m.display.risk_free_rate)} · benchmark CAGR {String(m.display.benchmark_cagr)}</span>}
      </div>

      <section className="tiles">
        {TILES.map((t) => {
          const raw = m?.raw[t.key] as number | null | undefined;
          return (
            <div key={t.key} className="tile">
              <small className="eyebrow">{t.label}</small>
              <span className={`tile-n serif ${t.tone && raw != null ? (raw >= 0 ? "up" : "down") : ""}`}>
                {m ? (t.tone && raw != null && raw > 0 ? "+" : "") + String(m.display[t.key] ?? "n/a") : f ? "n/a" : "…"}
              </span>
            </div>
          );
        })}
      </section>

      <section className="panel panel-pad chart-panel">
        <h2 className="serif" style={{ fontSize: 30 }}>Growth of {inr(10000)} vs benchmark</h2>
        <div className="legend" style={{ margin: "12px 0 6px" }}>
          {series.map((s) => <span key={s.id}><i className="swatch" style={{ width: 16, background: s.dashed ? `repeating-linear-gradient(90deg, ${s.color} 0 4px, transparent 4px 7px)` : s.color }} />{s.name}</span>)}
        </div>
        {series.length ? <LineChart series={series} yFormat={(v) => inr(v)} ariaLabel="Growth of 10,000 rupees, fund versus benchmark" /> : <div className="skeleton" style={{ height: 380 }} />}
      </section>

      <section className="panel panel-pad chart-panel">
        <h2 className="serif" style={{ fontSize: 30 }}>Underwater</h2>
        <p className="muted" style={{ margin: "4px 0 10px", fontSize: 13 }}>Distance below the previous peak NAV within this window.</p>
        {dd.length ? <LineChart series={dd} height={220} directLabels={false} yFormat={(v) => pct(v, 0)} tooltipFormat={(v) => pct(v)} ariaLabel="Drawdown from previous peak" /> : <div className="skeleton" style={{ height: 220 }} />}
      </section>

      <section className="fund-bottom">
        <div>
          <h2 className="serif" style={{ fontSize: 30, marginBottom: 12 }}>Scheme documents</h2>
          {f && f.documents.length === 0 && <p className="muted">No SID or KIM is indexed for this fund yet, so document questions about it will return &ldquo;insufficient data&rdquo;.</p>}
          <div className="docs">
            {f?.documents.map((d) => (
              <a key={d.source_url} href={d.source_url} target="_blank" rel="noreferrer" className="doc panel tilt">
                <span className="doc-type serif">{d.doc_type}</span>
                <span>
                  {d.doc_type === "SID" ? "Scheme Information Document" : "Key Information Memorandum"}
                  <span className="muted mono" style={{ display: "block", fontSize: 11 }}>{d.chunks} indexed passages{d.doc_date ? ` · ${fmtDate(d.doc_date)}` : ""} · open PDF ↗</span>
                </span>
              </a>
            ))}
          </div>
        </div>
        <div>
          <h2 className="serif" style={{ fontSize: 30, marginBottom: 12 }}>Ask about this fund</h2>
          <div style={{ display: "grid", gap: 8 }}>
            {asks.map((a) => (
              <Link key={a} href={`/ask?q=${encodeURIComponent(a)}`} className="example panel tilt">
                <span>{a}</span><span className="example-go">→</span>
              </Link>
            ))}
          </div>
        </div>
      </section>
    </div>
  );
}
