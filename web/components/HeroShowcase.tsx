"use client";

import { extent } from "d3-array";
import { scaleLinear, scaleTime } from "d3-scale";
import { area, curveMonotoneX, line } from "d3-shape";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api, type BenchSeries, type NavSeries, type ScatterPoint } from "@/lib/api";
import { inr, num, pct, shortAmc, shortName } from "@/lib/format";

type Loaded = { nav: NavSeries; bench: BenchSeries | null };

/**
 * Hero card that cycles through the categories, "asking" for the best 3-year Sharpe in each and
 * answering from the stored metrics, with the fund's real NAV against its benchmark TRI.
 */
export default function HeroShowcase({ picks }: { picks: ScatterPoint[] }) {
  const [i, setI] = useState(0);
  const [typed, setTyped] = useState(0);
  const [paused, setPaused] = useState(false);
  const cache = useRef(new Map<number, Loaded>());
  const [, force] = useState(0);
  const p = picks[i % Math.max(1, picks.length)];
  const question = p ? `Best 3-year Sharpe ratio among ${p.category.replace(/ Fund$/, "").toLowerCase()} funds?` : "";
  const done = typed >= question.length;

  // type the question, then hold the answer, then move to the next category
  useEffect(() => {
    if (!p) return;
    if (!done) {
      const t = setTimeout(() => setTyped((n) => n + 1), 28);
      return () => clearTimeout(t);
    }
    if (paused) return;
    const t = setTimeout(() => { setI((x) => (x + 1) % picks.length); setTyped(0); }, 6500);
    return () => clearTimeout(t);
  }, [typed, done, p, paused, picks.length]);

  // load this fund's NAV and benchmark (and warm the next one)
  useEffect(() => {
    const load = async (f?: ScatterPoint) => {
      if (!f || cache.current.has(f.scheme_code)) return;
      const [nav, bench] = await Promise.all([
        api.nav(f.scheme_code, 3),
        f.benchmark ? api.benchmark(f.benchmark, 3).catch(() => null) : Promise.resolve(null),
      ]);
      cache.current.set(f.scheme_code, { nav, bench });
      force((n) => n + 1);
    };
    load(p).catch(() => {});
    load(picks[(i + 1) % Math.max(1, picks.length)]).catch(() => {});
  }, [p, i, picks]);

  if (!p) return <div className="showcase skeleton" style={{ height: 470 }} />;
  const data = cache.current.get(p.scheme_code);

  return (
    <div className="showcase-wrap" onMouseEnter={() => setPaused(true)} onMouseLeave={() => setPaused(false)}>
      <div className="showcase-back" aria-hidden="true" />
      <div className="showcase panel">
        <div className="sc-bar">
          <span className="sc-dots"><i /><i /><i /></span>
          <span className="mono">fundsense · live data</span>
          <span className="sc-count mono">{(i % picks.length) + 1}/{picks.length}</span>
        </div>

        <div className="sc-q">
          <span className="sc-you mono">you</span>
          <span>{question.slice(0, typed)}<i className={`caret ${done ? "blink" : ""}`} /></span>
        </div>

        <div className={`sc-a ${done ? "show" : ""}`} key={p.scheme_code}>
          <span className="eyebrow">{p.category} · {shortAmc(p.amc)}</span>
          <Link href={`/funds/${p.scheme_code}`} className="sc-name serif">{shortName(p.scheme_name)}</Link>
          <div className="sc-metrics mono">
            <span><small>Sharpe</small><b className="lime">{num(p.sharpe)}</b></span>
            <span><small>CAGR</small><b>{pct(p.cagr)}</b></span>
            <span><small>Max DD</small><b>{pct(p.max_drawdown)}</b></span>
            <span><small>vs bench</small><b className={(p.outperformance ?? 0) >= 0 ? "up" : "down"}>{pct(p.outperformance, 2, true)}</b></span>
          </div>
          <Spark data={data} fundName={shortName(p.scheme_name)} />
        </div>

        <div className="sc-foot mono">
          <span>3-year metrics from AMFI NAV and Nifty TRI · {p.as_of}</span>
          <Link href="/ask">ask your own →</Link>
        </div>
      </div>
    </div>
  );
}

function Spark({ data, fundName }: { data?: Loaded; fundName: string }) {
  const w = 440, h = 130;
  if (!data) return <div className="skeleton" style={{ height: h, marginTop: 14 }} />;
  const f = data.nav.dates.map((d, k) => ({ t: new Date(d), v: (data.nav.nav[k] / data.nav.nav[0]) * 10000 }));
  const b = data.bench ? data.bench.dates.map((d, k) => ({ t: new Date(d), v: (data.bench!.value[k] / data.bench!.value[0]) * 10000 })) : [];
  const all = [...f, ...b];
  const x = scaleTime().domain(extent(all, (p) => p.t) as [Date, Date]).range([0, w]);
  const y = scaleLinear().domain(extent(all, (p) => p.v) as [number, number]).nice().range([h - 6, 6]);
  const ln = line<{ t: Date; v: number }>().x((p) => x(p.t)).y((p) => y(p.v)).curve(curveMonotoneX);
  const ar = area<{ t: Date; v: number }>().x((p) => x(p.t)).y0(h).y1((p) => y(p.v)).curve(curveMonotoneX);
  const lastF = f[f.length - 1], lastB = b[b.length - 1];
  return (
    <div className="sc-spark">
      <svg viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" role="img" aria-label={`Growth of 10,000 rupees in ${fundName} against its benchmark`}>
        <defs>
          <linearGradient id="sc-fill" x1="0" x2="0" y1="0" y2="1">
            <stop offset="0%" stopColor="#c8f05a" stopOpacity="0.22" />
            <stop offset="100%" stopColor="#c8f05a" stopOpacity="0" />
          </linearGradient>
        </defs>
        <path d={ar(f) ?? ""} fill="url(#sc-fill)" className="draw-in" />
        {b.length > 0 && <path d={ln(b) ?? ""} fill="none" stroke="#8a8778" strokeWidth={1.4} strokeDasharray="4 4" vectorEffect="non-scaling-stroke" />}
        <path d={ln(f) ?? ""} fill="none" stroke="#c8f05a" strokeWidth={2} vectorEffect="non-scaling-stroke" className="draw-in" />
      </svg>
      <div className="sc-legend mono">
        <span><i className="swatch" style={{ background: "#c8f05a" }} /> ₹10,000 → {inr(lastF.v)}</span>
        {lastB && <span><i className="swatch" style={{ background: "repeating-linear-gradient(90deg,#8a8778 0 4px,transparent 4px 7px)", width: 14 }} /> {data.bench!.index_name} TRI → {inr(lastB.v)}</span>}
      </div>
    </div>
  );
}
