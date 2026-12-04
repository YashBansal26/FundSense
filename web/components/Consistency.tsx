"use client";

import { useState } from "react";
import LineChart, { type Series } from "@/components/charts/LineChart";
import { api } from "@/lib/api";
import { fmtDate, pct, useData } from "@/lib/format";

/** Rolling-return chart and summary for one fund: every trailing N-year return, against the benchmark's. */
export default function Consistency({ code, fundName }: { code: number; fundName: string }) {
  const [years, setYears] = useState(3);
  const r = useData(`roll${code}:${years}`, () => api.rolling(code, years));
  const d = r.data;
  const raw = d?.raw;
  const series: Series[] = [];
  if (d && d.dates.length) {
    series.push({ id: "f", name: fundName, color: "#338ced", points: d.dates.map((x, i) => ({ d: new Date(x), v: d.fund[i] })) });
    const bp = d.dates.map((x, i) => ({ d: new Date(x), v: d.bench[i] })).filter((p): p is { d: Date; v: number } => p.v != null);
    if (bp.length) series.push({ id: "b", name: `${d.benchmark} TRI`, color: "#8a8778", dashed: true, points: bp });
  }
  const beat = raw?.pct_beat_benchmark as number | null | undefined;
  return (
    <section className="panel panel-pad chart-panel consistency">
      <div className="chart-head">
        <div>
          <h2 className="serif" style={{ fontSize: 30 }}>Consistency</h2>
          <p className="muted" style={{ margin: "4px 0 0", fontSize: 13 }}>
            The annualised return of every {years}-year holding period, by the day it ended. A steady fund keeps its line above the benchmark&rsquo;s.
          </p>
        </div>
        <div className="seg" role="group" aria-label="Rolling window">
          {[1, 3, 5].map((y) => <button key={y} className={y === years ? "on" : ""} onClick={() => setYears(y)}>{y}Y</button>)}
        </div>
      </div>
      {d && raw && !raw.insufficient_data && (
        <div className="roll-stats">
          <div className="roll-beat">
            <svg viewBox="0 0 120 120" aria-hidden="true">
              <circle cx="60" cy="60" r="50" className="ring-bg" />
              {beat != null && <circle cx="60" cy="60" r="50" className="ring-fg" strokeDasharray={`${beat * 314.16} 314.16`} />}
            </svg>
            <span><b className="serif">{beat != null ? pct(beat, 0) : "n/a"}</b><small>of windows beat the benchmark</small></span>
          </div>
          <dl className="roll-nums mono">
            <div><dt>Median</dt><dd>{String(d.display.median_return)}</dd></div>
            <div><dt>Worst</dt><dd className="down">{String(d.display.min_return)}</dd></div>
            <div><dt>Best</dt><dd className="up">{String(d.display.max_return)}</dd></div>
            <div><dt>Positive</dt><dd>{String(d.display.pct_positive)}</dd></div>
          </dl>
        </div>
      )}
      {d && raw?.insufficient_data && <p className="muted">Not enough NAV history for {years}-year rolling returns yet.</p>}
      {r.error && <div className="error-box">Couldn&rsquo;t load rolling returns: {r.error}</div>}
      {series.length > 0 && (
        <>
          <div className="legend" style={{ margin: "6px 0" }}>
            {series.map((s) => <span key={s.id}><i className="swatch" style={{ width: 16, background: s.dashed ? `repeating-linear-gradient(90deg, ${s.color} 0 4px, transparent 4px 7px)` : s.color }} />{s.name}</span>)}
          </div>
          <LineChart series={series} height={300} reference={{ value: 0, label: "0%" }} yFormat={(v) => pct(v, 0)} tooltipFormat={(v) => pct(v)}
            ariaLabel={`${years}-year rolling returns of ${fundName} against its benchmark`} />
          <p className="muted mono" style={{ fontSize: 11, marginTop: 8 }}>
            {raw?.observations as number} daily windows ending {fmtDate(String(raw?.first_end_date))} to {fmtDate(String(raw?.last_end_date))} · from AMFI NAVs and Nifty TRI
          </p>
        </>
      )}
      {!d && !r.error && <div className="skeleton" style={{ height: 300 }} />}
    </section>
  );
}
