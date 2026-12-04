"use client";

import Link from "next/link";
import type { ScatterPoint } from "@/lib/api";
import { pct, shortName } from "@/lib/format";

/** Scrolling tape of 3-year CAGR against each fund's category benchmark. */
export default function Ticker({ points }: { points?: ScatterPoint[] }) {
  const items = (points ?? [])
    .filter((p) => p.outperformance != null)
    .sort((a, b) => (b.outperformance ?? 0) - (a.outperformance ?? 0))
    .slice(0, 30);
  if (!items.length) return <div className="ticker" style={{ height: 44 }} />;
  const row = (dup: boolean) =>
    items.map((p) => (
      <Link key={(dup ? "d" : "") + p.scheme_code} href={`/funds/${p.scheme_code}`} className="ticker-item" tabIndex={dup ? -1 : 0}>
        <span className="n">{shortName(p.scheme_name)}</span>
        <span>{pct(p.cagr)}</span>
        <span className={(p.outperformance ?? 0) >= 0 ? "up" : "down"}>
          {(p.outperformance ?? 0) >= 0 ? "▲" : "▼"} {pct(p.outperformance, 2, true)}
        </span>
        <span className="muted">vs {p.benchmark} TRI · 3Y</span>
      </Link>
    ));
  return (
    <div className="ticker" aria-label="3-year CAGR and outperformance against category benchmark">
      <div className="ticker-track">
        {row(false)}
        {row(true)}
      </div>
    </div>
  );
}
