"use client";

import { extent } from "d3-array";
import { scaleLinear, scaleTime } from "d3-scale";
import { area, curveMonotoneX, line } from "d3-shape";
import { api } from "@/lib/api";
import { fmtDate, useData } from "@/lib/format";
import { useWidth } from "./charts/useSize";

/** Decorative hero art drawn from real data: the NIFTY 500 TRI over the last five years. */
export default function HeroLine() {
  const [ref, width] = useWidth<HTMLDivElement>(1400);
  const bench = useData("hero-bench", () => api.benchmark("NIFTY 500", 5));
  const h = 520;
  const d = bench.data;
  let linePath = "", areaPath = "", last: [number, number] | null = null;
  if (d && d.dates.length) {
    const pts = d.dates.map((s, i) => ({ t: new Date(s), v: d.value[i] }));
    const x = scaleTime().domain(extent(pts, (p) => p.t) as [Date, Date]).range([0, width]);
    const y = scaleLinear().domain(extent(pts, (p) => p.v) as [number, number]).range([h - 40, 60]);
    linePath = line<(typeof pts)[0]>().x((p) => x(p.t)).y((p) => y(p.v)).curve(curveMonotoneX)(pts) ?? "";
    areaPath = area<(typeof pts)[0]>().x((p) => x(p.t)).y0(h).y1((p) => y(p.v)).curve(curveMonotoneX)(pts) ?? "";
    const lp = pts[pts.length - 1];
    last = [x(lp.t), y(lp.v)];
  }
  return (
    <div className="hero-line" ref={ref} aria-hidden="true">
      <svg width={width} height={h}>
        <defs>
          <linearGradient id="hero-fill" x1="0" x2="0" y1="0" y2="1">
            <stop offset="0%" stopColor="#c8f05a" stopOpacity="0.16" />
            <stop offset="100%" stopColor="#c8f05a" stopOpacity="0" />
          </linearGradient>
        </defs>
        {areaPath && <path d={areaPath} fill="url(#hero-fill)" className="draw-in slow" />}
        {linePath && <path d={linePath} fill="none" stroke="#c8f05a" strokeOpacity="0.75" strokeWidth="1.6" className="draw-in slow" />}
        {last && (
          <g className="hero-dot">
            <circle cx={last[0] - 2} cy={last[1]} r="4" fill="#c8f05a" />
            <circle cx={last[0] - 2} cy={last[1]} r="4" fill="none" stroke="#c8f05a" className="ring" />
          </g>
        )}
      </svg>
      {d && (
        <span className="hero-caption mono">
          NIFTY 500 TRI · {fmtDate(d.dates[0])} to {fmtDate(d.dates[d.dates.length - 1])} · niftyindices.com
        </span>
      )}
    </div>
  );
}
