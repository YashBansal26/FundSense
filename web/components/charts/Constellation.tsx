"use client";

import { extent } from "d3-array";
import { scaleLinear, scaleSqrt } from "d3-scale";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import type { ScatterPoint } from "@/lib/api";
import { num, pct, shortAmc, shortName } from "@/lib/format";
import { useWidth } from "./useSize";

type Props = {
  points: ScatterPoint[];
  highlightCategory: string | null;
  focusCode: number | null;
  height?: number;
};

const SHARPE_RAYS = [0.5, 1];

export default function Constellation({ points, highlightCategory, focusCode, height = 600 }: Props) {
  const [ref, width] = useWidth<HTMLDivElement>(1000);
  const [hover, setHover] = useState<ScatterPoint | null>(null);
  const router = useRouter();
  const m = { top: 24, right: 28, bottom: 52, left: 64 };
  const iw = width - m.left - m.right;
  const ih = height - m.top - m.bottom;

  const valid = useMemo(() => points.filter((p) => p.cagr != null && p.volatility != null), [points]);
  const rf = valid.find((p) => p.risk_free_rate != null)?.risk_free_rate ?? null;

  const { x, y, r } = useMemo(() => {
    const xe = extent(valid, (p) => p.volatility!) as [number, number];
    const ye = extent(valid, (p) => p.cagr!) as [number, number];
    const xpad = ((xe[1] ?? 1) - (xe[0] ?? 0)) * 0.08 || 0.01;
    const ylo = Math.min(ye[0] ?? 0, rf ?? Infinity);
    const ypad = ((ye[1] ?? 1) - ylo) * 0.1 || 0.01;
    return {
      x: scaleLinear().domain([(xe[0] ?? 0) - xpad, (xe[1] ?? 1) + xpad]).range([0, iw]).nice(),
      y: scaleLinear().domain([ylo - ypad, (ye[1] ?? 1) + ypad]).range([ih, 0]).nice(),
      r: scaleSqrt().domain([0, 1.2]).range([2.2, 9]).clamp(true),
    };
  }, [valid, iw, ih, rf]);

  const inSel = (p: ScatterPoint) => !highlightCategory || p.category === highlightCategory;
  // label the three best risk-adjusted funds of the current selection (selective direct labels)
  const labelled = useMemo(
    () => new Set([...valid].filter(inSel).sort((a, b) => (b.sharpe ?? -9) - (a.sharpe ?? -9)).slice(0, 3).map((p) => p.scheme_code)),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [valid, highlightCategory],
  );

  const [x0, x1] = x.domain();
  const rays =
    rf == null
      ? []
      : SHARPE_RAYS.map((s) => {
          // y = rf + s * vol, clipped to the plot
          let xa = x0, ya = rf + s * xa;
          let xb = x1, yb = rf + s * xb;
          const [yl, yh] = y.domain();
          if (yb > yh) { xb = (yh - rf) / s; yb = yh; }
          if (ya < yl) { xa = (yl - rf) / s; ya = yl; }
          return { s, xa, ya, xb, yb };
        });

  const sorted = [...valid].sort((a, b) => Number(inSel(a)) - Number(inSel(b)));

  return (
    <div className="chart constellation" ref={ref}>
      <svg width={width} height={height} role="img" aria-label="Scatter of annualised volatility against CAGR for each fund">
        <defs>
          <radialGradient id="star-glow">
            <stop offset="0%" stopColor="#c8f05a" stopOpacity="0.55" />
            <stop offset="100%" stopColor="#c8f05a" stopOpacity="0" />
          </radialGradient>
          <filter id="soft" x="-50%" y="-50%" width="200%" height="200%">
            <feGaussianBlur stdDeviation="1.2" />
          </filter>
        </defs>
        <g transform={`translate(${m.left},${m.top})`}>
          <g className="grid">
            {y.ticks(6).map((t) => <line key={t} x1={0} x2={iw} y1={y(t)} y2={y(t)} strokeDasharray="1 5" />)}
            {x.ticks(8).map((t) => <line key={t} y1={0} y2={ih} x1={x(t)} x2={x(t)} strokeDasharray="1 5" />)}
          </g>
          <g className="axis">
            {y.ticks(6).map((t) => <text key={t} x={-12} y={y(t)} dy="0.32em" textAnchor="end">{pct(t, 0)}</text>)}
            {x.ticks(8).map((t) => <text key={t} x={x(t)} y={ih + 22} textAnchor="middle">{pct(t, 0)}</text>)}
            <text x={iw} y={ih + 44} textAnchor="end" fill="var(--paper-2)">annualised volatility (risk) →</text>
            <text transform={`translate(${-48},0) rotate(-90)`} textAnchor="end" fill="var(--paper-2)">↑ CAGR (return)</text>
          </g>

          {rf != null && y(rf) <= ih && (
            <g>
              <line x1={0} x2={iw} y1={y(rf)} y2={y(rf)} stroke="var(--paper-3)" strokeDasharray="2 5" />
              <text x={8} y={y(rf) - 7} fill="var(--paper-3)" fontSize={10.5} fontFamily="var(--mono)">risk-free {pct(rf)}</text>
            </g>
          )}
          {rays.map((ry) => (
            <g key={ry.s}>
              <line x1={x(ry.xa)} y1={y(ry.ya)} x2={x(ry.xb)} y2={y(ry.yb)} stroke="var(--lime)" strokeOpacity={0.28} strokeDasharray="6 6" />
              <text x={x(ry.xb) - 6} y={y(ry.yb) + 14} textAnchor="end" fill="var(--lime-dim)" fontSize={10.5} fontFamily="var(--mono)">
                Sharpe {ry.s.toFixed(1)}
              </text>
            </g>
          ))}

          {sorted.map((p, i) => {
            const on = inSel(p);
            const focus = p.scheme_code === focusCode;
            const cx = x(p.volatility!), cy = y(p.cagr!);
            const rr = r(Math.max(0, p.sharpe ?? 0));
            return (
              <g key={p.scheme_code} className="star" style={{ animationDelay: `${(i % 23) * 0.13}s` }}>
                {on && highlightCategory && <circle cx={cx} cy={cy} r={rr * 3.2} fill="url(#star-glow)" />}
                <circle cx={cx} cy={cy} r={rr}
                  fill={on ? (highlightCategory ? "var(--lime)" : "var(--paper)") : "var(--paper-3)"}
                  fillOpacity={on ? 0.92 : 0.22}
                  stroke="var(--ink)" strokeWidth={1.5} />
                {focus && <circle cx={cx} cy={cy} r={rr + 7} fill="none" stroke="var(--lime)" strokeWidth={1.5} className="ring" />}
              </g>
            );
          })}

          {valid.filter((p) => labelled.has(p.scheme_code) || p.scheme_code === focusCode).map((p) => {
            const cx = x(p.volatility!), cy = y(p.cagr!);
            const left = cx > iw - 200;
            return (
              <g key={"l" + p.scheme_code} pointerEvents="none">
                <line x1={cx} y1={cy} x2={cx + (left ? -18 : 18)} y2={cy - 18} stroke="var(--paper-3)" />
                <text x={cx + (left ? -22 : 22)} y={cy - 21} textAnchor={left ? "end" : "start"} fill="var(--paper)" fontSize={12}>
                  {shortName(p.scheme_name)}
                </text>
              </g>
            );
          })}

          {/* generous invisible hit targets */}
          {valid.map((p) => (
            <circle key={"h" + p.scheme_code} cx={x(p.volatility!)} cy={y(p.cagr!)} r={11} fill="transparent"
              style={{ cursor: "pointer" }}
              onMouseEnter={() => setHover(p)} onMouseLeave={() => setHover(null)}
              onClick={() => router.push(`/funds/${p.scheme_code}`)} />
          ))}
          {hover && <circle cx={x(hover.volatility!)} cy={y(hover.cagr!)} r={r(Math.max(0, hover.sharpe ?? 0)) + 4} fill="none" stroke="var(--paper)" pointerEvents="none" />}
        </g>
      </svg>
      {hover && (
        <div className="tooltip" style={{
          left: Math.min(m.left + x(hover.volatility!) + 18, width - 260),
          top: Math.max(0, m.top + y(hover.cagr!) - 60),
          width: 250,
        }}>
          <div style={{ fontSize: 13.5, marginBottom: 2 }}>{shortName(hover.scheme_name)}</div>
          <div className="t-head">{shortAmc(hover.amc)} · {hover.category}</div>
          <div className="t-row"><span>CAGR</span><span>{pct(hover.cagr)}</span></div>
          <div className="t-row"><span>Volatility</span><span>{pct(hover.volatility)}</span></div>
          <div className="t-row"><span>Sharpe</span><span>{num(hover.sharpe)}</span></div>
          <div className="t-row"><span>Max drawdown</span><span>{pct(hover.max_drawdown)}</span></div>
          <div className="t-row"><span>vs benchmark</span><span>{pct(hover.outperformance, 2, true)}</span></div>
          <div className="t-row"><span>Expense ratio</span><span>{hover.ter != null ? `${hover.ter.toFixed(2)}%` : "n/a"}</span></div>
          <div className="t-head" style={{ marginTop: 8, marginBottom: 0 }}>click to open the fund →</div>
        </div>
      )}
    </div>
  );
}
