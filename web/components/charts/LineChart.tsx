"use client";

import { bisector, extent, max, min } from "d3-array";
import { scaleLinear, scaleTime } from "d3-scale";
import { area, curveMonotoneX, line } from "d3-shape";
import { useMemo, useState } from "react";
import { useWidth } from "./useSize";

export type Pt = { d: Date; v: number };
export type Series = { id: string; name: string; color: string; points: Pt[]; dashed?: boolean; fill?: boolean };

type Props = {
  series: Series[];
  height?: number;
  yFormat: (v: number) => string;
  tooltipFormat?: (v: number) => string;
  reference?: { value: number; label: string };
  directLabels?: boolean;
  yDomain?: [number, number];
  ariaLabel: string;
};

const bis = bisector<Pt, Date>((p) => p.d).center;

export default function LineChart({ series, height = 380, yFormat, tooltipFormat, reference, directLabels = true, yDomain, ariaLabel }: Props) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<Date | null>(null);
  const showLabels = directLabels && series.length <= 4 && width > 640;
  const m = { top: 16, right: showLabels ? 170 : 16, bottom: 30, left: 56 };
  const iw = width - m.left - m.right;
  const ih = height - m.top - m.bottom;

  const { x, y } = useMemo(() => {
    const all = series.flatMap((s) => s.points);
    const xd = extent(all, (p) => p.d) as [Date, Date];
    let lo = min(all, (p) => p.v) ?? 0;
    let hi = max(all, (p) => p.v) ?? 1;
    if (reference) {
      lo = Math.min(lo, reference.value);
      hi = Math.max(hi, reference.value);
    }
    const pad = (hi - lo) * 0.06 || 1;
    return {
      x: scaleTime().domain(xd[0] ? xd : [new Date(), new Date()]).range([0, iw]),
      y: scaleLinear().domain(yDomain ?? [lo - pad, hi + pad]).nice().range([ih, 0]),
    };
  }, [series, iw, ih, reference, yDomain]);

  const path = line<Pt>().x((p) => x(p.d)).y((p) => y(p.v)).curve(curveMonotoneX);
  const fillPath = area<Pt>().x((p) => x(p.d)).y0(y(Math.min(0, y.domain()[1]))).y1((p) => y(p.v)).curve(curveMonotoneX);

  // end labels, pushed apart so they never collide
  const labels = useMemo(() => {
    if (!showLabels) return [];
    const ls = series
      .filter((s) => s.points.length)
      .map((s) => ({ s, y: y(s.points[s.points.length - 1].v), v: s.points[s.points.length - 1].v }))
      .sort((a, b) => a.y - b.y);
    for (let i = 1; i < ls.length; i++) if (ls[i].y - ls[i - 1].y < 30) ls[i].y = ls[i - 1].y + 30;
    const overflow = ls.length ? ls[ls.length - 1].y - ih : 0;
    if (overflow > 0) ls.forEach((l) => (l.y -= overflow));
    return ls;
  }, [series, y, showLabels, ih]);

  const xTicks = x.ticks(width < 600 ? 4 : 7);
  const yTicks = y.ticks(5);

  const hoverRows =
    hover &&
    series
      .map((s) => {
        const i = bis(s.points, hover);
        return s.points[i] ? { s, p: s.points[i] } : null;
      })
      .filter(Boolean) as { s: Series; p: Pt }[];
  const hx = hover ? x(hover) : 0;

  return (
    <div className="chart" ref={ref}>
      <svg width={width} height={height} role="img" aria-label={ariaLabel}
        onMouseMove={(e) => {
          const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect();
          const px = e.clientX - r.left - m.left;
          if (px < 0 || px > iw) return setHover(null);
          setHover(x.invert(px));
        }}
        onMouseLeave={() => setHover(null)}>
        <g transform={`translate(${m.left},${m.top})`}>
          <g className="grid">
            {yTicks.map((t) => <line key={t} x1={0} x2={iw} y1={y(t)} y2={y(t)} />)}
          </g>
          <g className="axis">
            {yTicks.map((t) => <text key={t} x={-10} y={y(t)} dy="0.32em" textAnchor="end">{yFormat(t)}</text>)}
            {xTicks.map((t) => (
              <text key={+t} x={x(t)} y={ih + 20} textAnchor="middle">
                {t.toLocaleDateString("en-IN", { month: "short", year: "2-digit" })}
              </text>
            ))}
          </g>
          {reference && (
            <g>
              <line x1={0} x2={iw} y1={y(reference.value)} y2={y(reference.value)} stroke="var(--paper-3)" strokeDasharray="2 4" />
              <text x={4} y={y(reference.value) - 6} fill="var(--paper-3)" fontSize={10.5} fontFamily="var(--mono)">{reference.label}</text>
            </g>
          )}
          {series.map((s) => s.fill && <path key={s.id + "f"} d={fillPath(s.points) ?? ""} fill={s.color} opacity={0.12} />)}
          {series.map((s) => (
            <path key={s.id} d={path(s.points) ?? ""} fill="none" stroke={s.color} strokeWidth={s.dashed ? 1.5 : 2}
              strokeDasharray={s.dashed ? "5 4" : undefined} strokeLinejoin="round" strokeLinecap="round"
              className="draw-in" />
          ))}
          {labels.map((l) => {
            const last = l.s.points[l.s.points.length - 1];
            return (
              <g key={l.s.id}>
                <line x1={x(last.d)} x2={iw + 10} y1={y(last.v)} y2={l.y} stroke={l.s.color} strokeOpacity={0.5} />
                <circle cx={x(last.d)} cy={y(last.v)} r={4} fill={l.s.color} stroke="var(--ink-2)" strokeWidth={2} />
                <text x={iw + 14} y={l.y - 3} fill="var(--paper)" fontSize={12}>{truncate(l.s.name, 22)}</text>
                <text x={iw + 14} y={l.y + 12} fill="var(--paper-3)" fontSize={11} fontFamily="var(--mono)">{(tooltipFormat ?? yFormat)(l.v)}</text>
              </g>
            );
          })}
          {hoverRows && (
            <g pointerEvents="none">
              <line x1={hx} x2={hx} y1={0} y2={ih} stroke="var(--paper-3)" strokeOpacity={0.6} />
              {hoverRows.map(({ s, p }) => (
                <circle key={s.id} cx={x(p.d)} cy={y(p.v)} r={4.5} fill={s.color} stroke="var(--ink)" strokeWidth={2} />
              ))}
            </g>
          )}
        </g>
      </svg>
      {hoverRows && hoverRows.length > 0 && (
        <div className="tooltip" style={{ left: Math.min(m.left + hx + 16, width - 250), top: m.top + 8 }}>
          <div className="t-head">{hoverRows[0].p.d.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}</div>
          {[...hoverRows].sort((a, b) => b.p.v - a.p.v).map(({ s, p }) => (
            <div className="t-row" key={s.id}>
              <span style={{ display: "flex", alignItems: "center", gap: 7 }}>
                <i className="swatch" style={{ background: s.color }} />
                {truncate(s.name, 26)}
              </span>
              <span>{(tooltipFormat ?? yFormat)(p.v)}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

const truncate = (s: string, n: number) => (s.length > n ? s.slice(0, n - 1) + "…" : s);
