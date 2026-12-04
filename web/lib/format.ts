"use client";

import { useEffect, useState } from "react";

// Display formatting only: every value is computed by the Python metrics engine.
export const pct = (v: number | null | undefined, digits = 2, sign = false) =>
  v == null || Number.isNaN(v) ? "n/a" : `${sign && v > 0 ? "+" : ""}${(v * 100).toFixed(digits)}%`;

export const num = (v: number | null | undefined, digits = 2) =>
  v == null || Number.isNaN(v) ? "n/a" : v.toFixed(digits);

export const inr = (v: number) =>
  "₹" + v.toLocaleString("en-IN", { maximumFractionDigits: 0 });

/** "HDFC Flexi Cap Fund - Direct Plan - Growth" -> "HDFC Flexi Cap Fund" */
export const shortName = (name: string) =>
  name
    .replace(/\s*-\s*Direct Plan.*$/i, "")
    .replace(/\s*\(erstwhile[^)]*\)/i, "")
    .replace(/\s*-\s*Growth.*$/i, "")
    .trim();

export const shortAmc = (amc: string) => amc.replace(/\s*Mutual Fund$/i, "");

export const fmtDate = (iso: string | null | undefined) =>
  iso ? new Date(iso + "T00:00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : "n/a";

/** Minimal fetch hook with loading/error state. Re-runs when `key` changes. */
export function useData<T>(key: string | null, load: () => Promise<T>) {
  const [state, setState] = useState<{ data?: T; error?: string; loading: boolean }>({ loading: !!key });
  useEffect(() => {
    if (!key) return;
    let live = true;
    setState((s) => ({ data: s.data, loading: true }));
    load()
      .then((data) => live && setState({ data, loading: false }))
      .catch((e: Error) => live && setState({ error: e.message, loading: false }));
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return state;
}
