"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useMemo, useState } from "react";
import HeroLine from "@/components/HeroLine";
import { Reveal } from "@/components/Motion";
import Ticker from "@/components/Ticker";
import { api, type ScatterPoint } from "@/lib/api";
import { fmtDate, num, pct, shortAmc, shortName, useData } from "@/lib/format";
import { use3D } from "@/lib/use3d";

// three.js loads only on capable devices, after the page is interactive
const Hero3D = dynamic(() => import("@/components/three/Hero3D"), { ssr: false });

const STAGES = [
  {
    k: "01",
    title: "SQL fetches",
    body: "Screening questions become guarded, read-only SQL over AMFI schemes, NAVs and expense ratios.",
    art: (
      <pre className="stage-code">
        <span className="kw">SELECT</span> scheme_name, cagr{"\n"}
        <span className="kw">FROM</span> fund_metrics{"\n"}
        <span className="kw">WHERE</span> outperformance {">"} 0{"\n"}
        <span className="kw">LIMIT</span> 50
      </pre>
    ),
  },
  {
    k: "02",
    title: "Python computes",
    body: "CAGR, volatility, Sharpe, Sortino, drawdown, alpha and beta come from a tested metrics engine, not a model.",
    art: (
      <div className="stage-formula serif">
        <span>Sharpe</span> = <span className="frac"><span><i>R</i><sub>p</sub> − <i>R</i><sub>f</sub></span><b /><span><i>σ</i><sub>p</sub></span></span>
      </div>
    ),
  },
  {
    k: "03",
    title: "Documents cite",
    body: "Strategy, risk and exit-load answers are retrieved from official SID and KIM PDFs, with the page number.",
    art: (
      <div className="stage-doc">
        <div className="doc-page"><i /><i /><i className="hl" /><i /><i style={{ width: "60%" }} /></div>
        <span className="mono">SID, p.38</span>
      </div>
    ),
  },
  {
    k: "04",
    title: "The LLM explains",
    body: "The model only plans and writes. A validator rejects any sentence carrying a number no tool produced.",
    art: (
      <div className="stage-stamp">
        <span>numbers</span>
        <b>VERIFIED</b>
        <span>against tool output</span>
      </div>
    ),
  },
];

export default function Home() {
  const router = useRouter();
  const [q, setQ] = useState("");
  const can3d = use3D();
  const [lit, setLit] = useState<{ c: string | null; n: number }>({ c: null, n: 0 });
  const onCategory = useCallback((c: string | null, n: number) => setLit({ c, n }), []);
  const health = useData("health", api.health);
  const scatter = useData("scatter3", () => api.scatter(3));

  const brightest = useMemo(() => {
    const best = new Map<string, ScatterPoint>();
    for (const p of scatter.data ?? []) {
      if (p.sharpe == null) continue;
      const cur = best.get(p.category);
      if (!cur || (cur.sharpe ?? -9) < p.sharpe) best.set(p.category, p);
    }
    return [...best.values()].sort((a, b) => a.category.localeCompare(b.category));
  }, [scatter.data]);
  const categories = new Set((scatter.data ?? []).map((p) => p.category)).size;

  const go = (text: string) => text.trim() && router.push(`/ask?q=${encodeURIComponent(text.trim())}`);

  return (
    <>
      <section className="hero">
        {can3d === false && <HeroLine />}
        {can3d && scatter.data && (
          <>
            <Hero3D points={scatter.data} onCategory={onCategory} />
            <div className="hero-legend mono">
              <b key={lit.c ?? "all"} className="rise">{lit.c ?? "150 funds"}</b>
              <span>{lit.c ? `${lit.n} funds lit up · ` : ""}every star is a real fund, placed by 3-year volatility, CAGR and max drawdown · size = Sharpe</span>
            </div>
          </>
        )}
        <div className="wrap hero-inner">
          <p className="eyebrow rise">
            <b>●</b> Live on AMFI data · NAV as of {health.data?.nav_as_of ? fmtDate(health.data.nav_as_of) : "…"}
          </p>
          <h1 className="display rise d1">
            Mutual funds,
            <br />
            <em>minus</em> the guesswork.
          </h1>
          <p className="lede rise d2">
            Ask about any of India&rsquo;s leading equity funds in plain English. FundSense pulls the numbers with SQL,
            computes them in Python, cites the scheme documents page by page, and lets the language model do only the
            talking.
          </p>
          <form className="hero-ask rise d3" onSubmit={(e) => { e.preventDefault(); go(q); }}>
            <input value={q} onChange={(e) => setQ(e.target.value)}
              placeholder="Which flexi cap funds beat the Nifty 500 over 3 years?" aria-label="Ask FundSense" />
            <button className="btn" type="submit">Ask <span aria-hidden>→</span></button>
          </form>
          <div className="hero-links rise d4">
            {["Large cap funds with expense ratio under 1%", "What is the investment strategy of Parag Parikh Flexi Cap Fund?"].map((s) => (
              <button key={s} className="chip" onClick={() => go(s)}>{s}</button>
            ))}
          </div>
        </div>
      </section>

      <Ticker points={scatter.data} />

      <Reveal as="section" className="wrap stats">
        <Stat value={health.data?.schemes} label="Direct Growth equity schemes tracked" />
        <Stat value={categories ? String(categories) : undefined} label="SEBI categories, each with a Nifty TRI benchmark" />
        <Stat value={health.data?.documents} label="official SID and KIM documents, indexed by page" />
        <Stat value="0" label="numbers the language model is allowed to invent" accent />
      </Reveal>

      <section className="wrap method" id="method">
        <Reveal className="method-head">
          <p className="eyebrow">How it works</p>
          <h2 className="h2">The language model <em>never</em> touches the math.</h2>
          <p className="lede">
            Most AI assistants guess at fund returns. FundSense splits the job four ways, so every figure on screen can
            be traced back to a query, a formula or a page.
          </p>
        </Reveal>
        <div className="stages">
          {STAGES.map((s, i) => (
            <Reveal key={s.k} delay={i * 110}>
            <article className="stage panel tilt">
              <div className="stage-art">{s.art}</div>
              <div className="stage-k mono">{s.k}</div>
              <h3 className="serif">{s.title}</h3>
              <p>{s.body}</p>
            </article>
            </Reveal>
          ))}
        </div>
      </section>

      <section className="wrap brightest">
        <Reveal className="brightest-head">
          <div>
            <p className="eyebrow">Brightest star in each category</p>
            <h2 className="h2">Best 3-year <em>Sharpe ratio</em>, by category.</h2>
          </div>
          <Link href="/constellation" className="btn ghost">Open the constellation →</Link>
        </Reveal>
        <div className="bright-grid">
          {scatter.loading && !scatter.data && Array.from({ length: 9 }).map((_, i) => <div key={i} className="skeleton" style={{ height: 150 }} />)}
          {scatter.error && <div className="error-box">Couldn&rsquo;t load metrics: {scatter.error}</div>}
          {brightest.map((p) => (
            <Link key={p.category} href={`/funds/${p.scheme_code}`} className="bright panel tilt">
              <span className="eyebrow">{p.category}</span>
              <span className="bright-name serif">{shortName(p.scheme_name)}</span>
              <span className="muted" style={{ fontSize: 12.5 }}>{shortAmc(p.amc)}</span>
              <span className="bright-nums mono">
                <span><small>Sharpe</small>{num(p.sharpe)}</span>
                <span><small>CAGR</small>{pct(p.cagr)}</span>
                <span><small>vs bench</small><em className={(p.outperformance ?? 0) >= 0 ? "up" : "down"}>{pct(p.outperformance, 2, true)}</em></span>
              </span>
            </Link>
          ))}
        </div>
        <p className="muted" style={{ fontSize: 12.5, marginTop: 14 }}>
          Ranked on the stored 3-year metrics. Past performance is not a guide to future returns, and a high Sharpe ratio is
          not a recommendation.
        </p>
      </section>

      <section className="wrap cta">
        <Reveal className="cta-card panel">
          <h2 className="h2">Have a question about a fund?</h2>
          <p className="lede">Screen, compare, or dig into a scheme document. Every answer shows its working.</p>
          <div style={{ display: "flex", gap: 12, flexWrap: "wrap", justifyContent: "center" }}>
            <Link href="/ask" className="btn">Start asking →</Link>
            <Link href="/compare" className="btn ghost">Compare funds</Link>
          </div>
        </Reveal>
      </section>
    </>
  );
}

function Stat({ value, label, accent }: { value?: string; label: string; accent?: boolean }) {
  return (
    <div className="stat">
      <div className={`stat-n serif ${accent ? "accent" : ""}`}>{value ?? <span className="skeleton" style={{ display: "inline-block", width: 90, height: 60 }} />}</div>
      <div className="stat-l">{label}</div>
    </div>
  );
}
