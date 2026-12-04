"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import FundPicker from "@/components/FundPicker";
import PageHead from "@/components/PageHead";
import LineChart, { type Series } from "@/components/charts/LineChart";
import { api, type Fund } from "@/lib/api";
import { fmtDate, inr, pct, shortAmc, shortName, useData } from "@/lib/format";

const AMOUNTS = [1000, 5000, 10000, 25000];
const START_YEARS = [2014, 2016, 2018, 2020, 2022];

export default function SipClient() {
  const params = useSearchParams();
  const router = useRouter();
  const funds = useData("funds", () => api.funds());
  const [code, setCode] = useState<number | null>(() => Number(params.get("f")) || null);
  const [amount, setAmount] = useState(() => Number(params.get("amt")) || 5000);
  const [start, setStart] = useState(() => params.get("from") || "2018-01");
  const [draftAmt, setDraftAmt] = useState(String(amount));

  const fund = useMemo(() => (funds.data ?? []).find((f) => f.scheme_code === code), [funds.data, code]);
  useEffect(() => {
    if (!code && funds.data?.length) {
      const ppfas = funds.data.find((f) => f.scheme_name.toLowerCase().startsWith("parag parikh flexi cap"));
      setCode((ppfas ?? funds.data[0]).scheme_code);
    }
  }, [code, funds.data]);

  useEffect(() => {
    const qs = new URLSearchParams();
    if (code) qs.set("f", String(code));
    qs.set("amt", String(amount));
    qs.set("from", start);
    router.replace(`/sip?${qs}`, { scroll: false });
  }, [code, amount, start, router]);

  const sip = useData(code ? `sip${code}:${amount}:${start}` : null, () => api.sip(code!, amount, `${start}-01`));
  const r = sip.data;
  const raw = r?.raw;

  const series: Series[] = [];
  if (r && r.schedule.length && fund) {
    const pts = r.schedule.map((p) => ({ d: new Date(p.date), ...p }));
    series.push({ id: "v", name: shortName(fund.scheme_name), color: "#338ced", fill: true, points: pts.map((p) => ({ d: p.d, v: p.value })) });
    if (pts.every((p) => p.benchmark_value != null)) series.push({ id: "b", name: `${r.benchmark} TRI`, color: "#8a8778", dashed: true, points: pts.map((p) => ({ d: p.d, v: p.benchmark_value! })) });
    series.push({ id: "i", name: "Money put in", color: "#ede6d6", points: pts.map((p) => ({ d: p.d, v: p.invested })) });
  }

  const years = useMemo(() => {
    if (!r) return [];
    const byYear = new Map<number, (typeof r.schedule)[0]>();
    for (const p of r.schedule) byYear.set(Number(p.date.slice(0, 4)), p);
    return [...byYear.entries()].map(([y, p]) => ({ y, ...p }));
  }, [r]);

  const ahead = raw?.value != null && raw?.benchmark_value != null ? raw.value - raw.benchmark_value : null;

  return (
    <div className="wrap">
      <PageHead
        index="05"
        eyebrow="SIP backtest"
        title={<>What if you had <em>started a SIP?</em></>}
        lede="Pick a fund, a monthly amount and a start month. FundSense replays every installment on the real AMFI NAV of that day, puts the same money into the benchmark TRI, and works out the XIRR."
        rail={[
          { label: "Installments", value: raw ? String(raw.installments) : undefined },
          { label: "XIRR", value: raw ? (raw.xirr != null ? pct(raw.xirr) : "n/a") : undefined, tone: "lime" },
          { label: "Benchmark XIRR", value: raw ? (raw.benchmark_xirr != null ? pct(raw.benchmark_xirr) : "n/a") : undefined },
          { label: "NAV history from", value: "Jan 2013" },
        ]}
      />

      <section className="sip-controls panel">
        <div className="sip-field sip-fund">
          <label className="eyebrow">Fund</label>
          {fund && (
            <div className="sip-chosen">
              <Link href={`/funds/${fund.scheme_code}`} className="serif">{shortName(fund.scheme_name)}</Link>
              <span className="muted mono">{fund.category} · {shortAmc(fund.amc)}</span>
            </div>
          )}
          <FundPicker funds={funds.data ?? []} exclude={code ? [code] : []} onPick={(f: Fund) => setCode(f.scheme_code)} placeholder="Change fund…" />
        </div>
        <div className="sip-field">
          <label className="eyebrow" htmlFor="sip-amt">Every month</label>
          <form className="sip-amt" onSubmit={(e) => { e.preventDefault(); const v = Math.round(Number(draftAmt)); if (v >= 100 && v <= 10_000_000) setAmount(v); }}>
            <span className="serif">₹</span>
            <input id="sip-amt" className="input" inputMode="numeric" value={draftAmt} onChange={(e) => setDraftAmt(e.target.value.replace(/[^\d]/g, ""))}
              onBlur={() => { const v = Math.round(Number(draftAmt)); if (v >= 100 && v <= 10_000_000) setAmount(v); else setDraftAmt(String(amount)); }} />
          </form>
          <div className="sip-chips">
            {AMOUNTS.map((a) => <button key={a} className={`chip ${a === amount ? "on" : ""}`} onClick={() => { setAmount(a); setDraftAmt(String(a)); }}>{inr(a)}</button>)}
          </div>
        </div>
        <div className="sip-field">
          <label className="eyebrow" htmlFor="sip-start">Starting</label>
          <input id="sip-start" className="input" type="month" min="2013-01" max={new Date().toISOString().slice(0, 7)} value={start}
            onChange={(e) => e.target.value && setStart(e.target.value)} />
          <div className="sip-chips">
            {START_YEARS.map((y) => <button key={y} className={`chip ${start === `${y}-01` ? "on" : ""}`} onClick={() => setStart(`${y}-01`)}>{y}</button>)}
          </div>
        </div>
      </section>

      {sip.error && <div className="error-box" style={{ marginTop: 14 }}>Couldn&rsquo;t run the backtest: {sip.error}</div>}
      {raw?.insufficient_data && <div className="error-box" style={{ marginTop: 14 }}>This fund has no NAVs in that range.</div>}

      {raw && !raw.insufficient_data && fund && (
        <>
          <section className="sip-hero">
            <p className="sip-sentence serif">
              {inr(amount)} a month from {fmtDate(raw.start_date)} became{" "}
              <b className="lime">{String(r!.display.value)}</b> by {fmtDate(raw.end_date)}.
            </p>
            {raw.start_adjusted && (
              <p className="muted" style={{ fontSize: 13 }}>
                This fund&rsquo;s NAV history starts later than {start}, so the plan begins at its first full month of data.
              </p>
            )}
            <div className="sip-stats">
              <div><small>Put in</small><b>{String(r!.display.invested)}</b></div>
              <div><small>Worth now</small><b>{String(r!.display.value)}</b></div>
              <div><small>Gain</small><b className={(raw.gain ?? 0) >= 0 ? "up" : "down"}>{String(r!.display.gain)}</b></div>
              <div><small>XIRR</small><b className="lime">{String(r!.display.xirr)}</b></div>
              <div><small>Same SIP in {r!.benchmark} TRI</small><b>{raw.benchmark_value != null ? String(r!.display.benchmark_value) : "n/a"}</b></div>
              <div><small>vs benchmark</small><b className={(ahead ?? 0) >= 0 ? "up" : "down"}>{ahead != null ? `${ahead >= 0 ? "+" : "−"}${inr(Math.abs(ahead))}` : "n/a"}</b></div>
            </div>
          </section>

          <section className="panel panel-pad chart-panel">
            <h2 className="serif" style={{ fontSize: 30 }}>Month by month</h2>
            <p className="muted" style={{ margin: "4px 0 0", fontSize: 13 }}>Value of the units held after each installment, against the money put in so far.</p>
            <div className="legend" style={{ margin: "12px 0 6px" }}>
              {series.map((s) => <span key={s.id}><i className="swatch" style={{ width: 16, background: s.dashed ? `repeating-linear-gradient(90deg, ${s.color} 0 4px, transparent 4px 7px)` : s.color }} />{s.name}</span>)}
            </div>
            <LineChart series={series} yFormat={(v) => inr(v)} ariaLabel={`Value of a ${inr(amount)} monthly SIP in ${shortName(fund.scheme_name)}`} />
          </section>

          <section className="sip-years">
            <h2 className="serif" style={{ fontSize: 30, marginBottom: 12 }}>Year by year</h2>
            <div className="tbl-wrap">
              <table className="tbl">
                <thead><tr><th>Year end</th><th className="num">Put in</th><th className="num">Worth</th><th className="num">Gain</th><th className="num">{r!.benchmark} TRI</th></tr></thead>
                <tbody>
                  {years.map((p) => (
                    <tr key={p.y}>
                      <td>{p.y} <span className="muted mono" style={{ fontSize: 11 }}>{fmtDate(p.date)}</span></td>
                      <td className="num">{inr(p.invested)}</td>
                      <td className="num">{inr(p.value)}</td>
                      <td className={`num ${p.value >= p.invested ? "up" : "down"}`}>{pct(p.value / p.invested - 1, 1, true)}</td>
                      <td className="num muted">{p.benchmark_value != null ? inr(p.benchmark_value) : "n/a"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="muted" style={{ fontSize: 12.5, marginTop: 10 }}>
              Each installment buys units at that day&rsquo;s NAV, or the next day with a NAV. Stamp duty, exit loads and taxes are left out.
              A backtest shows what happened, not what will happen.
            </p>
          </section>
        </>
      )}
      {!r && !sip.error && <div className="skeleton" style={{ height: 420, marginTop: 18 }} />}
    </div>
  );
}
