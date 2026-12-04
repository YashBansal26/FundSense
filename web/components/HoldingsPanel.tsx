"use client";

import Link from "next/link";
import { api } from "@/lib/api";
import { fmtDate, useData } from "@/lib/format";

const w = (v: number) => `${v.toFixed(2)}%`;

/** Top holdings and sector mix from the AMC's latest monthly portfolio disclosure. */
export default function HoldingsPanel({ code }: { code: number }) {
  const h = useData(`hold${code}`, () => api.holdings(code));
  if (h.error || (!h.loading && !h.data)) return null;     // AMC not covered yet
  const d = h.data;
  const top = d?.positions.slice(0, 10) ?? [];
  const max = Math.max(...top.map((p) => p.weight), 1);
  const sectors = d?.sectors.slice(0, 8) ?? [];
  const smax = Math.max(...sectors.map((s) => s.weight), 1);
  return (
    <section className="panel panel-pad hold">
      <div className="hold-head">
        <div>
          <h2 className="serif" style={{ fontSize: 30 }}>What it owns</h2>
          <p className="muted" style={{ margin: "4px 0 0", fontSize: 13 }}>
            {d ? <>From the AMC&rsquo;s portfolio disclosure as of {fmtDate(d.as_of)}: {d.count} holdings, top ten are {w(d.top10_weight)} of the fund.</> : "Loading the latest disclosure…"}
          </p>
        </div>
        <Link className="btn ghost" href={`/overlap?f=${code}`}>Check overlap</Link>
      </div>
      {d && (
        <div className="hold-grid">
          <ol className="hold-list">
            {top.map((p) => (
              <li key={p.isin}>
                <span className="hold-name">{p.instrument}<small className="muted">{p.industry ?? ""}</small></span>
                <span className="hold-bar"><i style={{ width: `${(p.weight / max) * 100}%` }} /></span>
                <b className="mono">{w(p.weight)}</b>
              </li>
            ))}
          </ol>
          <div className="hold-sectors">
            <h3 className="eyebrow">Sectors</h3>
            {sectors.map((s) => (
              <div key={s.industry} className="hold-sector">
                <span>{s.industry}</span>
                <span className="hold-bar"><i style={{ width: `${(s.weight / smax) * 100}%` }} /></span>
                <b className="mono">{w(s.weight)}</b>
              </div>
            ))}
            <a className="muted mono hold-src" href={d.source_url} target="_blank" rel="noreferrer">Source file ↗</a>
          </div>
        </div>
      )}
    </section>
  );
}
