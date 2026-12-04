"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import FundPicker from "@/components/FundPicker";
import PageHead from "@/components/PageHead";
import { api, type Fund, type OverlapPair } from "@/lib/api";
import { fmtDate, shortAmc, shortName, useData } from "@/lib/format";

const MAX = 3;
const COLORS = ["var(--s1)", "var(--s2)", "var(--s3)"];
const DEFAULTS = ["parag parikh flexi cap", "hdfc flexi cap"];
const w = (v: number) => `${v.toFixed(2)}%`;

/** Two circles whose shared area grows with the overlap. */
function Venn({ pct, a, b }: { pct: number; a: string; b: string }) {
  const r = 74;
  const d = 2 * r * (1 - Math.min(pct, 100) / 100) + 6;
  const cx = 130;
  return (
    <svg viewBox="0 0 260 170" className="ov-venn" role="img" aria-label={`Overlap ${w(pct)}`}>
      <circle cx={cx - d / 2} cy={85} r={r} fill={a} fillOpacity={0.22} stroke={a} strokeWidth={1.5} />
      <circle cx={cx + d / 2} cy={85} r={r} fill={b} fillOpacity={0.22} stroke={b} strokeWidth={1.5} />
    </svg>
  );
}

export default function OverlapClient() {
  const params = useSearchParams();
  const router = useRouter();
  const funds = useData("funds", () => api.funds());
  const coverage = useData("coverage", () => api.coverage());
  const [codes, setCodes] = useState<number[]>(() => (params.get("f") || "").split(",").map(Number).filter(Boolean).slice(0, MAX));
  const [pairIdx, setPairIdx] = useState(0);

  const covered = useMemo(() => new Set((coverage.data ?? []).filter((c) => c.as_of).map((c) => c.scheme_code)), [coverage.data]);
  const pickable = useMemo(() => (funds.data ?? []).filter((f) => covered.has(f.scheme_code)), [funds.data, covered]);
  const byCode = useMemo(() => new Map((funds.data ?? []).map((f) => [f.scheme_code, f])), [funds.data]);

  useEffect(() => {
    if (!codes.length && pickable.length) {
      const picks = DEFAULTS.map((n) => pickable.find((f) => f.scheme_name.toLowerCase().startsWith(n))).filter(Boolean) as Fund[];
      setCodes((picks.length === 2 ? picks : pickable.slice(0, 2)).map((f) => f.scheme_code));
    }
  }, [codes.length, pickable]);

  useEffect(() => {
    if (codes.length) router.replace(`/overlap?f=${codes.join(",")}`, { scroll: false });
    setPairIdx(0);
  }, [codes, router]);

  const ov = useData(codes.length >= 2 ? `ov${codes.join(",")}` : null, () => api.overlap(codes));
  const pairs = ov.data?.pairs ?? [];
  const pair: OverlapPair | undefined = pairs[pairIdx];
  const color = (code: number) => COLORS[codes.indexOf(code)] ?? "var(--bench)";
  const name = (code: number) => shortName(byCode.get(code)?.scheme_name ?? String(code));

  const amcs = useMemo(() => {
    const m = new Map<string, { loaded: number; total: number }>();
    for (const c of coverage.data ?? []) {
      const e = m.get(c.amc) ?? { loaded: 0, total: 0 };
      e.total += 1;
      if (c.as_of) e.loaded += 1;
      m.set(c.amc, e);
    }
    return [...m.entries()].map(([amc, e]) => ({ amc, ...e }));
  }, [coverage.data]);
  const loadedAmcs = amcs.filter((a) => a.loaded > 0);
  const missingAmcs = amcs.filter((a) => a.loaded === 0);
  const asOf = (coverage.data ?? []).map((c) => c.as_of).filter(Boolean).sort().at(-1) ?? null;
  const maxW = pair ? Math.max(...pair.common.slice(0, 15).flatMap((c) => [c.weight_a, c.weight_b]), 1) : 1;

  return (
    <div className="wrap">
      <PageHead
        index="07"
        eyebrow="Portfolio overlap"
        title={<>Do your funds own <em>the same stocks?</em></>}
        lede="Two funds with different names can hold much the same companies. FundSense reads every AMC's monthly portfolio disclosure, matches holdings by ISIN, and shows how much of your money is doubled up."
        rail={[
          { label: "Funds with holdings", value: coverage.data ? `${covered.size} of ${coverage.data.length}` : undefined },
          { label: "AMCs loaded", value: coverage.data ? `${loadedAmcs.length} of ${amcs.length}` : undefined },
          { label: "Disclosure month", value: asOf ? fmtDate(asOf) : coverage.data ? "n/a" : undefined },
          { label: "Overlap", value: pair ? w(pair.overlap_pct) : undefined, tone: "lime" },
        ]}
      />

      <section className="panel ov-controls">
        <div className="ov-chosen">
          {codes.map((c) => (
            <span key={c} className="ov-fund" style={{ borderColor: color(c) }}>
              <i style={{ background: color(c) }} />
              <Link href={`/funds/${c}`}>{name(c)}</Link>
              <small className="mono muted">{shortAmc(byCode.get(c)?.amc ?? "")}</small>
              {codes.length > 2 && <button aria-label={`Remove ${name(c)}`} onClick={() => setCodes(codes.filter((x) => x !== c))}>×</button>}
            </span>
          ))}
        </div>
        <FundPicker funds={pickable} exclude={codes} disabled={codes.length >= MAX}
          onPick={(f) => setCodes((cs) => (cs.length >= MAX ? cs : [...cs, f.scheme_code]))}
          placeholder={codes.length >= MAX ? "Three funds at most" : `Add a fund (${pickable.length} have holdings loaded)…`} />
      </section>

      {codes.length === 1 && <p className="muted ov-hint">Add a second fund above to see what the two have in common.</p>}
      {ov.error &&<div className="error-box" style={{ marginTop: 14 }}>Couldn&rsquo;t load the holdings: {ov.error}</div>}
      {!ov.data && !ov.error && codes.length >= 2 && <div className="skeleton" style={{ height: 360, marginTop: 18 }} />}

      {pairs.length > 0 && (
        <section className={`ov-pairs n${pairs.length}`}>
          {pairs.map((p, i) => (
            <button key={`${p.a}-${p.b}`} className={`ov-pair panel ${i === pairIdx ? "on" : ""}`} onClick={() => setPairIdx(i)}>
              <Venn pct={p.overlap_pct} a={color(p.a)} b={color(p.b)} />
              <b className="serif ov-big">{w(p.overlap_pct)}</b>
              <span className="ov-names"><em style={{ color: color(p.a) }}>{name(p.a)}</em> &amp; <em style={{ color: color(p.b) }}>{name(p.b)}</em></span>
              <span className="ov-sub mono">{p.common_count} common stocks · {p.count_a} and {p.count_b} held</span>
            </button>
          ))}
        </section>
      )}

      {pair && (
        <>
          <section className="ov-read">
            <p className="serif">
              <b className="lime">{w(pair.overlap_pct)}</b> of these two portfolios is the same money in the same companies.
              The {pair.common_count} shared stocks make up <span style={{ color: color(pair.a) }}>{w(pair.common_weight_a)}</span> of {name(pair.a)} and{" "}
              <span style={{ color: color(pair.b) }}>{w(pair.common_weight_b)}</span> of {name(pair.b)}.
            </p>
          </section>

          <section className="panel panel-pad">
            <h2 className="serif" style={{ fontSize: 30 }}>Stocks they both hold</h2>
            <p className="muted" style={{ margin: "4px 0 16px", fontSize: 13 }}>
              Weight in each fund, % of net assets. The overlap counts the smaller of the two for each stock.
            </p>
            <div className="ov-fly-head mono">
              <span style={{ color: color(pair.a) }}>{name(pair.a)}</span><span /><span style={{ color: color(pair.b) }}>{name(pair.b)}</span>
            </div>
            <div className="ov-fly">
              {pair.common.slice(0, 15).map((c) => (
                <div key={c.isin} className="ov-row">
                  <div className="ov-bar l"><span className="mono">{w(c.weight_a)}</span><i style={{ width: `${(c.weight_a / maxW) * 100}%`, background: color(pair.a) }} /></div>
                  <div className="ov-stock"><b>{c.instrument}</b><small className="muted">{c.industry ?? ""}</small></div>
                  <div className="ov-bar r"><i style={{ width: `${(c.weight_b / maxW) * 100}%`, background: color(pair.b) }} /><span className="mono">{w(c.weight_b)}</span></div>
                </div>
              ))}
            </div>
            {pair.common.length > 15 && (
              <details className="ov-more">
                <summary className="mono">{pair.common.length - 15} more common stocks</summary>
                <div className="tbl-wrap">
                  <table className="tbl">
                    <thead><tr><th>Stock</th><th>Industry</th><th className="num">{name(pair.a)}</th><th className="num">{name(pair.b)}</th></tr></thead>
                    <tbody>
                      {pair.common.slice(15).map((c) => (
                        <tr key={c.isin}><td>{c.instrument}</td><td className="muted">{c.industry ?? ""}</td><td className="num">{w(c.weight_a)}</td><td className="num">{w(c.weight_b)}</td></tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </details>
            )}
            {pair.common.length === 0 && <p className="muted">These two funds have no stock in common.</p>}
          </section>
        </>
      )}

      <section className="ov-coverage">
        <h3 className="eyebrow">Where the holdings come from</h3>
        <p className="muted">
          Each AMC publishes every scheme&rsquo;s full portfolio within ten days of month end, as Excel files on its own site.
          FundSense downloads them each month and matches stocks by ISIN.
          {ov.data && Object.keys(ov.data.as_of).length > 0 && <> Holdings shown are as of {fmtDate(Object.values(ov.data.as_of)[0])}.</>}
        </p>
        {coverage.data && (
          <div className="ov-amcs">
            {loadedAmcs.map((a) => <span key={a.amc} className="chip on">{shortAmc(a.amc)} · {a.loaded}/{a.total}</span>)}
            {missingAmcs.map((a) => <span key={a.amc} className="chip">{shortAmc(a.amc)}</span>)}
          </div>
        )}
        {missingAmcs.length > 0 && (
          <p className="muted" style={{ fontSize: 12.5 }}>Greyed AMCs don&rsquo;t publish their files at an address FundSense can fetch automatically yet, so their funds can&rsquo;t be compared here.</p>
        )}
      </section>
    </div>
  );
}
