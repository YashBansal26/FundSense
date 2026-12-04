"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import LineChart, { type Series } from "@/components/charts/LineChart";
import Consistency from "@/components/Consistency";
import HoldingsPanel from "@/components/HoldingsPanel";
import { api, type ScatterPoint } from "@/lib/api";
import { fmtDate, inr, num, pct, shortAmc, shortName, useData } from "@/lib/format";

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
  const peers = useData(`scatter${years}`, () => api.scatter(years));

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
  const endF = series[0]?.points.at(-1)?.v;
  const endB = series[1]?.points.at(-1)?.v;
  const asks = f ? [
    `What is the investment strategy of ${name}?`,
    `What is the exit load of ${name}?`,
    `What are the main risk factors of ${name}?`,
  ] : [];

  return (
    <div className="wrap">
      <div className="fund-top">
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
            <Link className="btn ghost" href={`/sip?f=${f.scheme_code}`}>Backtest a SIP</Link>
            <Link className="btn ghost" href={`/ask?q=${encodeURIComponent(`Compare the 3-year and 5-year Sharpe, Sortino and max drawdown of ${name}`)}`}>Ask about it</Link>
          </div>
        )}
      </header>
      <aside className="growth-card panel rise d2">
        <span className="eyebrow">{years}-year journey of {inr(10000)}</span>
        <span className="growth-n serif">{endF != null ? inr(endF) : <span className="skeleton" style={{ display: "inline-block", width: 200, height: 64 }} />}</span>
        {endF != null && <span className={`mono ${endF >= 10000 ? "up" : "down"}`}>{pct(endF / 10000 - 1, 1, true)} in total</span>}
        {endB != null && (
          <div className="growth-vs mono">
            <span><i className="swatch" style={{ background: "#338ced" }} />this fund</span><b>{inr(endF!)}</b>
            <span><i className="swatch" style={{ background: "repeating-linear-gradient(90deg,#8a8778 0 4px,transparent 4px 7px)", width: 14 }} />{bench.data?.index_name} TRI</span><b>{inr(endB)}</b>
          </div>
        )}
        {endF != null && endB != null && (
          <span className="growth-verdict">{endF >= endB ? "Ahead of" : "Behind"} its benchmark by <b className={endF >= endB ? "up" : "down"}>{inr(Math.abs(endF - endB))}</b></span>
        )}
      </aside>
      </div>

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

      {f && peers.data && <PeerRanks code={f.scheme_code} category={f.category} ter={f.ter} points={peers.data} years={years} />}

      <section className="panel panel-pad chart-panel">
        <h2 className="serif" style={{ fontSize: 30 }}>Growth of {inr(10000)} vs benchmark</h2>
        <div className="legend" style={{ margin: "12px 0 6px" }}>
          {series.map((s) => <span key={s.id}><i className="swatch" style={{ width: 16, background: s.dashed ? `repeating-linear-gradient(90deg, ${s.color} 0 4px, transparent 4px 7px)` : s.color }} />{s.name}</span>)}
        </div>
        {series.length ? <LineChart series={series} yFormat={(v) => inr(v)} ariaLabel="Growth of 10,000 rupees, fund versus benchmark" /> : <div className="skeleton" style={{ height: 380 }} />}
      </section>

      {f && <Consistency code={f.scheme_code} fundName={name} />}
      {f && <HoldingsPanel code={f.scheme_code} />}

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

const RANKS: { key: keyof ScatterPoint; label: string; better: "high" | "low"; fmt: (v: number) => string }[] = [
  { key: "cagr", label: "CAGR", better: "high", fmt: (v) => pct(v) },
  { key: "sharpe", label: "Sharpe", better: "high", fmt: (v) => num(v) },
  { key: "volatility", label: "Volatility", better: "low", fmt: (v) => pct(v) },
  { key: "max_drawdown", label: "Max drawdown", better: "high", fmt: (v) => pct(v) },
  { key: "ter", label: "Expense ratio", better: "low", fmt: (v) => `${v.toFixed(2)}%` },
];

/** Where this fund sits among its category peers, one strip per metric: every peer is a tick, this fund is the lime dot. */
function PeerRanks({ code, category, points, years }: { code: number; category: string; ter: number | null; points: ScatterPoint[]; years: number }) {
  const peers = points.filter((p) => p.category === category);
  if (peers.length < 3 || !peers.some((p) => p.scheme_code === code)) return null;
  return (
    <section className="panel panel-pad peers">
      <div className="chart-head">
        <div>
          <h2 className="serif" style={{ fontSize: 30 }}>Among {peers.length} {category.replace(/ Fund$/, "").toLowerCase()} peers</h2>
          <p className="muted" style={{ margin: "4px 0 0", fontSize: 13 }}>Each tick is a fund in the same category over {years} years. The right end of every strip is the better end.</p>
        </div>
      </div>
      <div className="peer-rows">
        {RANKS.map((r) => {
          const vals = peers.map((p) => ({ code: p.scheme_code, v: p[r.key] as number | null })).filter((x): x is { code: number; v: number } => x.v != null);
          const me = vals.find((x) => x.code === code);
          if (!me || vals.length < 3) return null;
          const lo = Math.min(...vals.map((x) => x.v)), hi = Math.max(...vals.map((x) => x.v));
          const pos = (v: number) => { const t = hi === lo ? 0.5 : (v - lo) / (hi - lo); return (r.better === "high" ? t : 1 - t) * 100; };
          const rank = 1 + vals.filter((x) => (r.better === "high" ? x.v > me.v : x.v < me.v)).length;
          return (
            <div key={r.key} className="peer-row">
              <span className="peer-label">{r.label}</span>
              <div className="peer-strip" role="img" aria-label={`${r.label}: ranked ${rank} of ${vals.length}`}>
                {vals.filter((x) => x.code !== code).map((x) => <i key={x.code} style={{ left: `${pos(x.v)}%` }} />)}
                <b style={{ left: `${pos(me.v)}%` }}><span className="mono">{r.fmt(me.v)}</span></b>
              </div>
              <span className={`peer-rank mono ${rank <= Math.ceil(vals.length / 4) ? "lime" : ""}`}>#{rank}<small> of {vals.length}</small></span>
            </div>
          );
        })}
      </div>
    </section>
  );
}
