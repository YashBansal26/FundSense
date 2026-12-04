"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { api, type ScatterPoint } from "@/lib/api";
import PageHead, { median } from "@/components/PageHead";
import { fmtDate, num, pct, shortAmc, shortName, useData } from "@/lib/format";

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

  const all3 = m3.data ?? [];
  const beat = all3.filter((p) => (p.outperformance ?? -1) > 0).length;
  const withBench = all3.filter((p) => p.outperformance != null).length;
  const shelf = useMemo(() => cats.map((c) => {
    const ps = (m3.data ?? []).filter((p) => p.category === c);
    const n = (funds.data ?? []).filter((f) => f.category === c).length;
    const ob = ps.filter((p) => p.outperformance != null);
    return { c, n, cagr: median(ps.map((p) => p.cagr)), ter: median((funds.data ?? []).filter((f) => f.category === c).map((f) => f.ter)), beat: ob.filter((p) => (p.outperformance ?? 0) > 0).length, of: ob.length };
  }), [cats, m3.data, funds.data]);
  const maxCagr = Math.max(0.0001, ...rows.map((r) => Math.abs(r.m?.cagr ?? 0)));
  const maxSharpe = Math.max(0.0001, ...rows.map((r) => Math.abs(r.m?.sharpe ?? 0)));

  const th = (k: SortKey, label: string, cls = "num") => (
    <th className={cls}>
      <button className="sort" onClick={() => setSort({ k, dir: sort.k === k ? (-sort.dir as 1 | -1) : k === "scheme_name" || k === "ter" || k === "volatility" ? 1 : -1 })}>
        {label} {sort.k === k ? (sort.dir === 1 ? "↑" : "↓") : ""}
      </button>
    </th>
  );

  return (
    <div className="wrap">
      <PageHead
        index="04"
        eyebrow="The universe"
        title={<>{funds.data?.length ?? "…"} funds, <em>one table.</em></>}
        lede="Direct Growth plans across India’s major equity categories. Pick a category on the shelf, then sort by anything. Figures are 3-year metrics."
        rail={[
          { label: "Beat their benchmark", value: withBench ? <>{beat}<small> / {withBench}</small></> : undefined, tone: "lime" },
          { label: "Median 3Y CAGR", value: all3.length ? pct(median(all3.map((p) => p.cagr))) : undefined },
          { label: "Median expense ratio", value: funds.data ? `${median(funds.data.map((f) => f.ter))?.toFixed(2)}%` : undefined },
          { label: "Metrics as of", value: all3[0] ? fmtDate(all3[0].as_of) : undefined },
        ]}
      />

      <div className="shelf">
        <button className={`shelf-card ${!cat ? "on" : ""}`} onClick={() => setCat(null)}>
          <span className="eyebrow">All categories</span>
          <span className="shelf-n serif">{funds.data?.length ?? "…"}</span>
          <span className="shelf-sub mono">{beat} of {withBench} beat benchmark</span>
          <span className="shelf-bar"><i style={{ width: withBench ? `${(beat / withBench) * 100}%` : 0 }} /></span>
        </button>
        {shelf.map((s) => (
          <button key={s.c} className={`shelf-card ${cat === s.c ? "on" : ""}`} onClick={() => setCat(cat === s.c ? null : s.c)}>
            <span className="eyebrow">{s.c.replace(/ Fund$/, "")}</span>
            <span className="shelf-n serif">{s.n}<small> funds</small></span>
            <span className="shelf-sub mono">median {pct(s.cagr)} · TER {s.ter != null ? `${s.ter.toFixed(2)}%` : "n/a"}</span>
            <span className="shelf-bar" title={`${s.beat} of ${s.of} beat the benchmark`}><i style={{ width: s.of ? `${(s.beat / s.of) * 100}%` : 0 }} /></span>
          </button>
        ))}
      </div>
      <p className="muted mono" style={{ fontSize: 11, margin: "-6px 0 18px" }}>The lime bar on each card is the share of its funds that beat their benchmark over 3 years.</p>

      <div className="dir-controls">
        <input className="input" style={{ maxWidth: 360 }} placeholder="Filter by name or AMC…" value={q} onChange={(e) => setQ(e.target.value)} />
        <span className="muted mono" style={{ fontSize: 12 }}>{rows.length} shown{cat ? ` in ${cat}` : ""}</span>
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
                <td className="num"><span className="cell-bar"><i style={{ width: `${(Math.abs(m?.cagr ?? 0) / maxCagr) * 100}%` }} className={(m?.cagr ?? 0) < 0 ? "neg" : ""} /><b>{pct(m?.cagr)}</b></span></td>
                <td className={`num ${m?.outperformance == null ? "" : m.outperformance >= 0 ? "up" : "down"}`}>{pct(m?.outperformance, 2, true)}</td>
                <td className="num">{pct(m?.volatility)}</td>
                <td className="num"><span className="cell-bar s"><i style={{ width: `${(Math.max(0, m?.sharpe ?? 0) / maxSharpe) * 100}%` }} /><b>{num(m?.sharpe)}</b></span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted" style={{ fontSize: 12.5, marginTop: 10 }}>n/a means the fund lacks three years of NAV history or a matched TER disclosure.</p>
    </div>
  );
}
