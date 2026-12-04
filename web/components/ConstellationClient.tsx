"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import Constellation from "@/components/charts/Constellation";
import FundPicker from "@/components/FundPicker";
import PageHead, { median } from "@/components/PageHead";
import { api, type Fund } from "@/lib/api";
import { fmtDate, num, pct, shortAmc, shortName, useData } from "@/lib/format";
import { use3D } from "@/lib/use3d";

const Constellation3D = dynamic(() => import("@/components/three/Constellation3D"), {
  ssr: false,
  loading: () => <div className="skeleton" style={{ height: 620 }} />,
});

export default function ConstellationClient() {
  const [years, setYears] = useState(3);
  const [cat, setCat] = useState<string | null>(null);
  const [focus, setFocus] = useState<number | null>(null);
  const [table, setTable] = useState(false);
  const can3d = use3D();
  const [mode, setMode] = useState<"2d" | "3d" | null>(null);
  useEffect(() => {
    if (can3d !== null && mode === null) setMode(can3d ? "3d" : "2d");
  }, [can3d, mode]);
  const data = useData(`scatter${years}`, () => api.scatter(years));
  const points = useMemo(() => data.data ?? [], [data.data]);
  const cats = useMemo(() => [...new Set(points.map((p) => p.category))].sort(), [points]);
  const asFunds: Fund[] = points.map((p) => ({ scheme_code: p.scheme_code, scheme_name: p.scheme_name, amc: p.amc, category: p.category, benchmark: p.benchmark, ter: p.ter }));
  const focused = points.find((p) => p.scheme_code === focus);
  const brightest = points.reduce<(typeof points)[0] | undefined>((b, p) => (p.sharpe != null && (!b || (b.sharpe ?? -9) < p.sharpe) ? p : b), undefined);
  const shown = points.filter((p) => !cat || p.category === cat).sort((a, b) => (b.sharpe ?? -9) - (a.sharpe ?? -9));

  return (
    <div className="wrap">
      <PageHead
        index="03"
        eyebrow="Risk vs return"
        title={<>Every fund is a <em>star.</em></>}
        lede="Further right means a bumpier ride, higher up means more growth, and bigger stars earned more return per unit of risk. In 3D, depth adds the worst peak-to-trough fall. In 2D, dashed rays are lines of equal Sharpe ratio."
        rail={[
          { label: `Median CAGR · ${years}Y`, value: points.length ? pct(median(points.map((p) => p.cagr))) : undefined },
          { label: "Median volatility", value: points.length ? pct(median(points.map((p) => p.volatility))) : undefined },
          { label: "Beat benchmark", value: points.length ? <>{points.filter((p) => (p.outperformance ?? -1) > 0).length}<small> / {points.filter((p) => p.outperformance != null).length}</small></> : undefined, tone: "lime" },
          { label: "Brightest star", value: brightest ? <span className="rail-name">{shortName(brightest.scheme_name).replace(/ Fund$/, "")}</span> : undefined },
        ]}
      />

      <div className="sky-controls">
        <div className="seg" role="group" aria-label="Period">
          {[1, 3, 5].map((y) => <button key={y} className={y === years ? "on" : ""} onClick={() => setYears(y)}>{y}Y</button>)}
        </div>
        {can3d && (
          <div className="seg" role="group" aria-label="View">
            <button className={mode === "3d" ? "on" : ""} onClick={() => setMode("3d")}>3D</button>
            <button className={mode === "2d" ? "on" : ""} onClick={() => setMode("2d")}>2D</button>
          </div>
        )}
        <div className="cat-chips">
          <button className={`chip lime ${!cat ? "on" : ""}`} onClick={() => setCat(null)}>All {points.length || ""}</button>
          {cats.map((c) => (
            <button key={c} className={`chip lime ${cat === c ? "on" : ""}`} onClick={() => setCat(cat === c ? null : c)}>
              {c.replace(/ Fund$/, "")}
            </button>
          ))}
        </div>
      </div>

      <section className="sky panel">
        <div className="sky-top">
          <div style={{ width: "min(420px, 100%)" }}>
            <FundPicker funds={asFunds} onPick={(f) => setFocus(f.scheme_code)} placeholder="Find a fund in the sky…" />
          </div>
          <div className="sky-key">
            <span><i className="k-dot" /> one fund</span>
            <span><i className="k-big" /> bigger = higher Sharpe</span>
            {mode === "2d" ? <span><i className="k-ray" /> equal-Sharpe ray</span> : <span>depth = max drawdown</span>}
            <button className="chip" onClick={() => setTable(!table)}>{table ? "Show chart" : "Show as table"}</button>
          </div>
        </div>
        {focused && (
          <div className="focus-card">
            <span><b>{shortName(focused.scheme_name)}</b> <span className="muted">· {focused.category}</span></span>
            <span className="mono">CAGR {pct(focused.cagr)} · vol {pct(focused.volatility)} · Sharpe {num(focused.sharpe)}</span>
            <Link href={`/funds/${focused.scheme_code}`} className="chip">Open →</Link>
            <button className="chip" onClick={() => setFocus(null)}>×</button>
          </div>
        )}
        {data.error && <div className="error-box">Couldn&rsquo;t load metrics: {data.error}</div>}
        {data.loading && !data.data && <div className="skeleton" style={{ height: 600 }} />}
        {data.data && !table && mode === "3d" && <Constellation3D points={points} highlightCategory={cat} focusCode={focus} />}
        {data.data && !table && mode === "2d" && <Constellation points={points} highlightCategory={cat} focusCode={focus} />}
        {data.data && table && (
          <div className="tbl-wrap" style={{ maxHeight: 600 }}>
            <table className="tbl">
              <thead>
                <tr><th>Fund</th><th>Category</th><th className="num">CAGR</th><th className="num">Volatility</th><th className="num">Sharpe</th><th className="num">Max DD</th><th className="num">vs bench</th></tr>
              </thead>
              <tbody>
                {shown.map((p) => (
                  <tr key={p.scheme_code}>
                    <td><Link href={`/funds/${p.scheme_code}`}>{shortName(p.scheme_name)}</Link> <span className="muted" style={{ fontSize: 12 }}>{shortAmc(p.amc)}</span></td>
                    <td className="muted">{p.category}</td>
                    <td className="num">{pct(p.cagr)}</td>
                    <td className="num">{pct(p.volatility)}</td>
                    <td className="num">{num(p.sharpe)}</td>
                    <td className="num">{pct(p.max_drawdown)}</td>
                    <td className={`num ${(p.outperformance ?? 0) >= 0 ? "up" : "down"}`}>{pct(p.outperformance, 2, true)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="muted mono" style={{ fontSize: 11, margin: "12px 4px 0" }}>
          {shown.length} funds{cat ? ` in ${cat}` : ""} · {years}-year metrics as of {fmtDate(points[0]?.as_of)}{mode === "2d" ? " · labels mark the top three by Sharpe" : ""} · click a star to open the fund
        </p>
      </section>
    </div>
  );
}
