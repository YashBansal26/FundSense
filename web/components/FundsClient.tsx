"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { api, type ScatterPoint } from "@/lib/api";
import { num, pct, shortAmc, shortName, useData } from "@/lib/format";

type SortKey = "scheme_name" | "ter" | "cagr" | "volatility" | "sharpe" | "outperformance";

export default function FundsClient() {
  const funds = useData("funds", () => api.funds());
  const m3 = useData("scatter3", () => api.scatter(3));
  const [q, setQ] = useState("");
  const [cat, setCat] = useState<string | null>(null);
  const [sort, setSort] = useState<{ k: SortKey; dir: 1 | -1 }>({ k: "scheme_name", dir: 1 });

  const metrics = useMemo(() => new Map((m3.data ?? []).map((p) => [p.scheme_code, p])), [m3.data]);
  const cats = useMemo(() => [...new Set((funds.data ?? []).map((f) => f.category))].sort(), [funds.data]);

  const rows = useMemo(() => {
    const terms = q.toLowerCase().split(/\s+/).filter(Boolean);
    const list = (funds.data ?? [])
      .filter((f) => !cat || f.category === cat)
      .filter((f) => terms.every((t) => `${f.scheme_name} ${f.amc}`.toLowerCase().includes(t)))
      .map((f) => ({ f, m: metrics.get(f.scheme_code) as ScatterPoint | undefined }));
    const val = (r: (typeof list)[0]) =>
      sort.k === "scheme_name" ? r.f.scheme_name : sort.k === "ter" ? r.f.ter : (r.m?.[sort.k] ?? null);
    return list.sort((a, b) => {
      const va = val(a), vb = val(b);
      if (va == null) return 1;
      if (vb == null) return -1;
      return (va < vb ? -1 : va > vb ? 1 : 0) * sort.dir;
    });
  }, [funds.data, metrics, q, cat, sort]);

  const th = (k: SortKey, label: string, cls = "num") => (
    <th className={cls}>
      <button className="sort" onClick={() => setSort({ k, dir: sort.k === k ? (-sort.dir as 1 | -1) : k === "scheme_name" || k === "ter" || k === "volatility" ? 1 : -1 })}>
        {label} {sort.k === k ? (sort.dir === 1 ? "↑" : "↓") : ""}
      </button>
    </th>
  );

  return (
    <div className="wrap">
      <header className="page-head">
        <p className="eyebrow rise"><b>●</b> The universe</p>
        <h1 className="h2 rise d1">{funds.data?.length ?? "…"} funds, <em>one table.</em></h1>
        <p className="lede rise d2">Direct Growth plans of India&rsquo;s major equity categories. Sort by anything; 3-year metrics shown.</p>
      </header>
      <div className="dir-controls">
        <input className="input" style={{ maxWidth: 360 }} placeholder="Filter by name or AMC…" value={q} onChange={(e) => setQ(e.target.value)} />
        <div className="cat-chips">
          <button className={`chip lime ${!cat ? "on" : ""}`} onClick={() => setCat(null)}>All</button>
          {cats.map((c) => <button key={c} className={`chip lime ${cat === c ? "on" : ""}`} onClick={() => setCat(cat === c ? null : c)}>{c.replace(/ Fund$/, "")}</button>)}
        </div>
      </div>
      {funds.error && <div className="error-box">Couldn&rsquo;t reach the API: {funds.error}</div>}
      <div className="tbl-wrap dir-table">
        <table className="tbl">
          <thead>
            <tr>
              {th("scheme_name", "Fund", "")}
              <th>Category</th>
              {th("ter", "TER")}
              {th("cagr", "CAGR 3Y")}
              {th("outperformance", "vs bench")}
              {th("volatility", "Volatility")}
              {th("sharpe", "Sharpe")}
            </tr>
          </thead>
          <tbody>
            {funds.loading && !funds.data && Array.from({ length: 8 }).map((_, i) => (
              <tr key={i}><td colSpan={7}><div className="skeleton" style={{ height: 18 }} /></td></tr>
            ))}
            {rows.map(({ f, m }) => (
              <tr key={f.scheme_code}>
                <td>
                  <Link href={`/funds/${f.scheme_code}`} className="dir-name">{shortName(f.scheme_name)}</Link>
                  <div className="muted" style={{ fontSize: 12 }}>{shortAmc(f.amc)}</div>
                </td>
                <td className="muted">{f.category}</td>
                <td className="num">{f.ter != null ? `${f.ter.toFixed(2)}%` : "n/a"}</td>
                <td className="num">{pct(m?.cagr)}</td>
                <td className={`num ${m?.outperformance == null ? "" : m.outperformance >= 0 ? "up" : "down"}`}>{pct(m?.outperformance, 2, true)}</td>
                <td className="num">{pct(m?.volatility)}</td>
                <td className="num">{num(m?.sharpe)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted" style={{ fontSize: 12.5, marginTop: 10 }}>n/a means the fund lacks three years of NAV history or a matched TER disclosure.</p>
    </div>
  );
}
