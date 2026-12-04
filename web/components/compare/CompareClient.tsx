"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import FundPicker from "@/components/FundPicker";
import PageHead from "@/components/PageHead";
import LineChart, { type Series } from "@/components/charts/LineChart";
import { api, type BenchSeries, type Fund, type MetricSet, type NavSeries, type RollingSeries } from "@/lib/api";
import { fmtDate, inr, pct, shortAmc, shortName, useData } from "@/lib/format";

const COLORS = ["var(--s1)", "var(--s2)", "var(--s3)", "var(--s4)"];
const HEX = ["#338ced", "#e76624", "#00a888", "#d28e05"];
const MAX = 4;

type Sel = { code: number; slot: number };
type Loaded = { metrics: MetricSet; nav: NavSeries; rolling: RollingSeries | null };

// which direction is "better" for each metric (null = no winner, e.g. beta)
const ROWS: { key: string; label: string; better: "high" | "low" | null; hint: string }[] = [
  { key: "cagr", label: "CAGR", better: "high", hint: "Compound annual growth of NAV" },
  { key: "benchmark_cagr", label: "Benchmark CAGR", better: null, hint: "Category Nifty TRI over the same window" },
  { key: "outperformance", label: "Outperformance", better: "high", hint: "CAGR minus benchmark CAGR" },
  { key: "volatility", label: "Volatility", better: "low", hint: "Annualised standard deviation of daily returns" },
  { key: "sharpe", label: "Sharpe", better: "high", hint: "Excess return per unit of total risk" },
  { key: "sortino", label: "Sortino", better: "high", hint: "Excess return per unit of downside risk" },
  { key: "max_drawdown", label: "Max drawdown", better: "high", hint: "Worst peak-to-trough fall" },
  { key: "alpha", label: "Alpha (Jensen)", better: "high", hint: "Return beyond what beta explains" },
  { key: "beta", label: "Beta", better: null, hint: "Sensitivity to the benchmark" },
  { key: "tracking_error", label: "Tracking error", better: null, hint: "Volatility of return difference vs benchmark" },
];

// consistency rows, from every daily trailing window of the selected length
const ROLL_ROWS: { key: string; label: string; hint: string }[] = [
  { key: "median_return", label: "Rolling median", hint: "Median of every N-year return" },
  { key: "min_return", label: "Worst rolling", hint: "Lowest N-year return" },
  { key: "pct_beat_benchmark", label: "Beat benchmark", hint: "Share of N-year windows ahead of the TRI" },
];

export default function CompareClient() {
  const params = useSearchParams();
  const router = useRouter();
  const funds = useData("funds", () => api.funds());
  const [sel, setSel] = useState<Sel[]>(() =>
    (params.get("f") ?? "").split(",").map(Number).filter(Boolean).slice(0, MAX).map((code, slot) => ({ code, slot })),
  );
  const [years, setYears] = useState(() => Number(params.get("y")) || 3);
  const [benchOn, setBenchOn] = useState<string | null>(null);
  const cache = useRef(new Map<string, Loaded>());
  const benchCache = useRef(new Map<string, BenchSeries>());
  const [, force] = useState(0);
  const [errors, setErrors] = useState<string[]>([]);

  const byCode = useMemo(() => new Map((funds.data ?? []).map((f) => [f.scheme_code, f])), [funds.data]);
  const chosen = sel.map((s) => ({ ...s, fund: byCode.get(s.code) })).filter((s): s is Sel & { fund: Fund } => !!s.fund);
  const benches = [...new Set(chosen.map((c) => c.fund.benchmark).filter(Boolean))] as string[];
  const activeBench = benchOn && benches.includes(benchOn) ? benchOn : benches[0] ?? null;

  // drop codes from the URL that are not in the universe
  useEffect(() => {
    if (funds.data && sel.some((s) => !byCode.has(s.code))) setSel(sel.filter((s) => byCode.has(s.code)));
  }, [funds.data, byCode, sel]);

  // keep the URL shareable
  useEffect(() => {
    const qs = new URLSearchParams();
    if (sel.length) qs.set("f", sel.map((s) => s.code).join(","));
    if (years !== 3) qs.set("y", String(years));
    router.replace(`/compare${qs.size ? `?${qs}` : ""}`, { scroll: false });
  }, [sel, years, router]);

  // load metrics + NAV for each selected fund, and the benchmark series
  useEffect(() => {
    let live = true;
    if (!funds.data) return;
    const jobs = sel.filter((s) => byCode.has(s.code)).map(async ({ code }) => {
      const k = `${code}:${years}`;
      if (cache.current.has(k)) return;
      const [metrics, nav, rolling] = await Promise.all([api.metrics(code, years), api.nav(code, years), api.rolling(code, years).catch(() => null)]);
      cache.current.set(k, { metrics, nav, rolling });
    });
    if (activeBench && !benchCache.current.has(`${activeBench}:${years}`)) {
      jobs.push(api.benchmark(activeBench, years).then((b) => void benchCache.current.set(`${activeBench}:${years}`, b)));
    }
    Promise.allSettled(jobs).then((rs) => {
      if (!live) return;
      setErrors(rs.filter((r) => r.status === "rejected").map((r) => String((r as PromiseRejectedResult).reason)));
      force((n) => n + 1);
    });
    return () => { live = false; };
  }, [sel, years, activeBench, funds.data, byCode]);

  const loaded = chosen.map((c) => ({ ...c, data: cache.current.get(`${c.code}:${years}`) }));
  const ready = loaded.filter((l) => l.data) as (typeof loaded[0] & { data: Loaded })[];
  const bench = activeBench ? benchCache.current.get(`${activeBench}:${years}`) : undefined;

  const growth: Series[] = ready.map((l) => {
    const { dates, nav } = l.data.nav;
    return { id: String(l.code), name: shortName(l.fund.scheme_name), color: HEX[l.slot], points: dates.map((d, i) => ({ d: new Date(d), v: (nav[i] / nav[0]) * 10000 })) };
  });
  if (bench && ready.length) {
    growth.push({ id: "bench", name: `${bench.index_name} TRI`, color: "#8a8778", dashed: true, points: bench.dates.map((d, i) => ({ d: new Date(d), v: (bench.value[i] / bench.value[0]) * 10000 })) });
  }
  const underwater: Series[] = ready.map((l) => ({
    id: String(l.code), name: shortName(l.fund.scheme_name), color: HEX[l.slot],
    points: l.data.nav.dates.map((d, i) => ({ d: new Date(d), v: l.data.nav.drawdown[i] })),
  }));

  const add = (f: Fund) => {
    if (sel.length >= MAX) return;
    const used = new Set(sel.map((s) => s.slot));
    const slot = [0, 1, 2, 3].find((s) => !used.has(s)) ?? 0;
    setSel([...sel, { code: f.scheme_code, slot }]);
  };
  const remove = (code: number) => setSel(sel.filter((s) => s.code !== code));

  const presets = useMemo(() => {
    const find = (s: string) => (funds.data ?? []).find((f) => f.scheme_name.toLowerCase().startsWith(s));
    return [
      ["parag parikh flexi cap", "hdfc flexi cap", "kotak flexi cap"],
      ["hdfc mid cap", "kotak mid cap", "axis midcap"],
      ["sbi small cap", "nippon india small cap", "axis small cap"],
    ].map((names) => names.map(find).filter(Boolean) as Fund[]).filter((g) => g.length >= 2);
  }, [funds.data]);

  return (
    <div className="wrap">
      <PageHead
        index="02"
        eyebrow="Compare"
        title={<>Put funds <em>head to head.</em></>}
        lede="Pick up to four funds. Metrics are computed live from daily NAVs against each fund’s category Nifty TRI, and the scorecard marks the winner of every row."
        rail={[
          { label: "Funds on the scale", value: <>{chosen.length}<small> / {MAX}</small></> },
          { label: "Window", value: `${years} years` },
          { label: "Benchmarks", value: chosen.length ? String(benches.length) : "0" },
          { label: "Universe", value: funds.data ? String(funds.data.length) : undefined },
        ]}
      />

      <div className="compare-bar panel">
        <div className="compare-pick">
          <FundPicker funds={funds.data ?? []} exclude={sel.map((s) => s.code)} onPick={add} disabled={sel.length >= MAX} />
        </div>
        <div className="seg" role="group" aria-label="Period">
          {[1, 3, 5].map((y) => <button key={y} className={y === years ? "on" : ""} onClick={() => setYears(y)}>{y}Y</button>)}
        </div>
      </div>

      {chosen.length > 0 && (
        <div className="pills">
          {chosen.map((c) => (
            <span key={c.code} className="pill" style={{ ["--c" as string]: COLORS[c.slot] }}>
              <i />
              <Link href={`/funds/${c.code}`}>{shortName(c.fund.scheme_name)}</Link>
              <button aria-label={`Remove ${c.fund.scheme_name}`} onClick={() => remove(c.code)}>×</button>
            </span>
          ))}
        </div>
      )}

      {funds.error && <div className="error-box">Couldn&rsquo;t reach the API: {funds.error}</div>}
      {errors.length > 0 && <div className="error-box" style={{ marginTop: 12 }}>Some data failed to load: {errors[0]}</div>}

      {chosen.length === 0 && !funds.loading && (
        <div className="compare-empty panel">
          <p className="serif" style={{ fontSize: 30, margin: 0 }}>Nothing on the scale yet.</p>
          <p className="muted">Search above, or start from one of these match-ups:</p>
          <div className="matchups">
            {presets.map((g) => (
              <button key={g[0].scheme_code} className="matchup panel tilt" onClick={() => setSel(g.map((f, slot) => ({ code: f.scheme_code, slot })))}>
                <span className="eyebrow">{g[0].category}</span>
                {g.map((f, i) => (
                  <span key={f.scheme_code} className="matchup-row"><i style={{ background: COLORS[i] }} />{shortName(f.scheme_name).replace(/ Fund$/, "")}</span>
                ))}
                <span className="example-go">→</span>
              </button>
            ))}
          </div>
        </div>
      )}

      {chosen.length > 0 && (
        <>
          {ready.length > 0 && <Verdict loaded={loaded} growth={growth} />}
          <section className="panel panel-pad chart-panel">
            <div className="chart-head">
              <div>
                <h2 className="serif" style={{ fontSize: 30 }}>Growth of {inr(10000)}</h2>
                <p className="muted" style={{ margin: "4px 0 0", fontSize: 13 }}>
                  NAV rebased to {inr(10000)} at the start of the {years}-year window. Dashed line: benchmark TRI.
                </p>
              </div>
              {benches.length > 1 && (
                <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                  {benches.map((b) => <button key={b} className={`chip ${b === activeBench ? "on" : ""}`} onClick={() => setBenchOn(b)}>{b}</button>)}
                </div>
              )}
            </div>
            <Legend items={growth} />
            {ready.length ? (
              <LineChart series={growth} yFormat={(v) => inr(v)} ariaLabel={`Growth of 10,000 rupees over ${years} years`} />
            ) : <div className="skeleton" style={{ height: 380 }} />}
          </section>

          <section className="panel panel-pad chart-panel">
            <div className="chart-head">
              <div>
                <h2 className="serif" style={{ fontSize: 30 }}>The pain chart</h2>
                <p className="muted" style={{ margin: "4px 0 0", fontSize: 13 }}>How far each fund sat below its own previous peak, day by day.</p>
              </div>
            </div>
            <Legend items={underwater} />
            {ready.length ? (
              <LineChart series={underwater.map((s) => ({ ...s, fill: underwater.length === 1 }))} height={240} directLabels={false}
                yFormat={(v) => pct(v, 0)} tooltipFormat={(v) => pct(v)} ariaLabel="Drawdown from previous peak" />
            ) : <div className="skeleton" style={{ height: 240 }} />}
          </section>

          <section className="scorecard">
            <div className="chart-head" style={{ marginBottom: 14 }}>
              <h2 className="serif" style={{ fontSize: 30 }}>Scorecard <span className="muted mono" style={{ fontSize: 13 }}>· {years}Y</span></h2>
              {ready[0] && <span className="muted mono" style={{ fontSize: 12 }}>
                {fmtDate(String(ready[0].data.metrics.raw.start_date))} to {fmtDate(String(ready[0].data.metrics.raw.end_date))} · risk-free {String(ready[0].data.metrics.display.risk_free_rate)}
              </span>}
            </div>
            <div className="tbl-wrap">
              <table className="tbl score">
                <thead>
                  <tr>
                    <th>Metric</th>
                    {loaded.map((l) => (
                      <th key={l.code} className="num"><span className="th-fund"><i style={{ background: COLORS[l.slot] }} />{shortName(l.fund.scheme_name)}</span></th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td>Expense ratio <small className="muted">latest TER</small></td>
                    {loaded.map((l) => {
                      const best = winner(loaded.map((x) => x.fund.ter), "low");
                      return <td key={l.code} className={`num ${best === l.fund.ter && loaded.length > 1 ? "best" : ""}`}>{l.fund.ter != null ? `${l.fund.ter.toFixed(2)}%` : "n/a"}</td>;
                    })}
                  </tr>
                  {ROWS.map((row) => {
                    const raws = loaded.map((l) => (l.data?.metrics.raw[row.key] as number | null) ?? null);
                    const best = row.better ? winner(raws, row.better) : null;
                    return (
                      <tr key={row.key}>
                        <td title={row.hint}>{row.label} <small className="muted">{row.hint}</small></td>
                        {loaded.map((l, i) => (
                          <td key={l.code} className={`num ${best != null && raws[i] === best && loaded.length > 1 ? "best" : ""}`}>
                            {l.data ? String(l.data.metrics.display[row.key] ?? "n/a") : "…"}
                          </td>
                        ))}
                      </tr>
                    );
                  })}
                  {ROLL_ROWS.map((row) => {
                    const raws = loaded.map((l) => (l.data?.rolling?.raw[row.key] as number | null | undefined) ?? null);
                    const best = winner(raws, "high");
                    return (
                      <tr key={row.key} className="roll-row">
                        <td title={row.hint}>{row.label} <small className="muted">{row.hint.replace("N-year", `${years}-year`)}</small></td>
                        {loaded.map((l, i) => (
                          <td key={l.code} className={`num ${best != null && raws[i] === best && loaded.length > 1 ? "best" : ""}`}>
                            {l.data ? (l.data.rolling && !l.data.rolling.raw.insufficient_data ? String(l.data.rolling.display[row.key]) : "n/a") : "…"}
                          </td>
                        ))}
                      </tr>
                    );
                  })}
                  <tr>
                    <td>Benchmark</td>
                    {loaded.map((l) => <td key={l.code} className="num muted">{l.fund.benchmark ?? "n/a"} TRI</td>)}
                  </tr>
                  <tr>
                    <td>AMC</td>
                    {loaded.map((l) => <td key={l.code} className="num muted">{shortAmc(l.fund.amc)}</td>)}
                  </tr>
                </tbody>
              </table>
            </div>
            <p className="muted" style={{ fontSize: 12.5, marginTop: 10 }}>
              <span className="best-key">best</span> marks the strongest value in a row where higher or lower is clearly better. Beta and tracking error have no winner.
            </p>
          </section>
        </>
      )}
    </div>
  );
}

type LoadedRow = { code: number; slot: number; fund: Fund; data?: Loaded };

/** One card per fund: how many scorecard rows it wins and where 10,000 rupees ended up. */
function Verdict({ loaded, growth }: { loaded: LoadedRow[]; growth: Series[] }) {
  const scored = ROWS.filter((r) => r.better);
  const wins = loaded.map((l) => {
    let w = 0;
    for (const r of scored) {
      const raws = loaded.map((x) => (x.data?.metrics.raw[r.key] as number | null) ?? null);
      const best = winner(raws, r.better!);
      if (best != null && (l.data?.metrics.raw[r.key] as number | null) === best) w++;
    }
    const ters = loaded.map((x) => x.fund.ter);
    if (loaded.length > 1 && l.fund.ter != null && l.fund.ter === winner(ters, "low")) w++;
    return w;
  });
  const total = scored.length + 1;
  const top = Math.max(...wins);
  return (
    <section className="verdict">
      {loaded.map((l, i) => {
        const end = growth.find((g) => g.id === String(l.code))?.points.at(-1)?.v;
        const lead = loaded.length > 1 && wins[i] === top && wins.filter((w) => w === top).length === 1;
        return (
          <div key={l.code} className={`verdict-card panel ${lead ? "lead" : ""}`} style={{ ["--c" as string]: COLORS[l.slot] }}>
            <span className="eyebrow">{lead ? "Wins the most rows" : shortAmc(l.fund.amc)}</span>
            <Link href={`/funds/${l.code}`} className="verdict-name serif">{shortName(l.fund.scheme_name)}</Link>
            <div className="verdict-nums mono">
              <span><small>rows won</small><b>{loaded.length > 1 ? `${wins[i]} / ${total}` : "n/a"}</b></span>
              <span><small>₹10,000 became</small><b>{end != null ? inr(end) : "…"}</b></span>
            </div>
            {loaded.length > 1 && <span className="verdict-bar"><i style={{ width: `${(wins[i] / total) * 100}%` }} /></span>}
          </div>
        );
      })}
    </section>
  );
}

function winner(vals: (number | null | undefined)[], dir: "high" | "low") {
  const xs = vals.filter((v): v is number => v != null && !Number.isNaN(v));
  if (!xs.length) return null;
  return dir === "high" ? Math.max(...xs) : Math.min(...xs);
}

function Legend({ items }: { items: Series[] }) {
  return (
    <div className="legend" style={{ margin: "14px 0 8px" }}>
      {items.map((s) => (
        <span key={s.id}>
          <i className="swatch" style={{ background: s.dashed ? `repeating-linear-gradient(90deg, ${s.color} 0 4px, transparent 4px 7px)` : s.color, width: 16 }} />
          {s.name}
        </span>
      ))}
    </div>
  );
}
