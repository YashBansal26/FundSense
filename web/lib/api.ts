// Typed client for the FundSense FastAPI backend (proxied at /api).

export type Fund = {
  scheme_code: number;
  scheme_name: string;
  amc: string;
  category: string;
  benchmark: string | null;
  ter: number | null;
};

export type Health = {
  status: "ok" | "degraded";
  schemes?: string;
  nav_as_of?: string;
  documents?: string;
  error?: string;
  expected_nav?: string;
  stale?: boolean;
  last_refresh?: string | null;
  refreshing?: boolean;
};

export type ScatterPoint = {
  scheme_code: number;
  scheme_name: string;
  amc: string;
  category: string;
  benchmark: string | null;
  ter: number | null;
  as_of: string;
  cagr: number | null;
  volatility: number | null;
  max_drawdown: number | null;
  sharpe: number | null;
  sortino: number | null;
  alpha: number | null;
  beta: number | null;
  benchmark_cagr: number | null;
  outperformance: number | null;
  risk_free_rate: number | null;
};

export type MetricKey =
  | "cagr"
  | "benchmark_cagr"
  | "outperformance"
  | "volatility"
  | "sharpe"
  | "sortino"
  | "max_drawdown"
  | "alpha"
  | "beta"
  | "tracking_error";

export type MetricSet = {
  raw: Record<string, number | string | boolean | null>;
  display: Record<string, string | number | boolean | null>;
};

export type FundDetail = Fund & {
  isin: string | null;
  plan: string;
  option: string;
  ter_month: string | null;
  nav: number | null;
  nav_date: string | null;
  metrics: MetricSet[];
  rolling: { raw: Record<string, number | string | null>; display: Record<string, string | number | null> }[];
  documents: { doc_type: "SID" | "KIM"; source_url: string; doc_date: string | null; chunks: number }[];
};

export type Display = Record<string, string | number | boolean | null>;
export type RollingSeries = {
  scheme_code: number; window_years: number; benchmark: string | null;
  raw: Record<string, number | string | boolean | null>; display: Display;
  dates: string[]; fund: number[]; bench: (number | null)[];
};
export type RollingRow = {
  scheme_code: number; scheme_name: string; category: string; as_of: string; observations: number; first_end_date: string;
  min_return: number | null; median_return: number | null; max_return: number | null; pct_positive: number | null; pct_beat_benchmark: number | null;
};
export type SipPoint = { date: string; nav: number; units: number; invested: number; value: number; benchmark_value: number | null };
export type SipResult = {
  scheme_code: number; benchmark: string | null;
  raw: { amount: number; installments: number; invested: number; value: number | null; gain: number | null; xirr: number | null;
    benchmark_value: number | null; benchmark_xirr: number | null; start_date: string | null; end_date: string | null;
    start_adjusted: boolean; insufficient_data: boolean; absolute_return: number | null; units: number; final_nav: number | null };
  display: Display;
  schedule: SipPoint[];
};

export type EvalSummary = {
  fundsense: Record<string, number | null | Record<string, unknown>> & { ragas?: Record<string, unknown> };
  baseline: Record<string, number | null>;
  sources?: Record<string, Record<string, number>>;
};
export type Stats = {
  days: number; answers: number; latency_p50_s: number | null; latency_p95_s: number | null; avg_tokens: number | null;
  avg_cost_usd: number | null; total_cost_usd: number | null; avg_llm_calls: number | null; validation_pass_rate: number | null;
  refusals: number; since: string | null; tracing: string;
  daily: { day: string; answers: number; latency_p50_s: number | null; cost_usd: number | null }[];
  languages: { language: string; n: number }[];
  models: { provider: string; model: string; n: number }[];
  prices_usd_per_million: Record<string, [number, number]>;
};

export type NavSeries = { scheme_code: number; dates: string[]; nav: number[]; drawdown: number[] };
export type BenchSeries = { index_name: string; dates: string[]; value: number[] };

export type Citation = { ref: number; citation: string; source_url: string; page: number; section: string | null };

export type ToolOutput = {
  tool: "filter_funds" | "get_metrics" | "get_rolling_returns" | "sip_backtest" | "get_overlap" | "search_docs";
  sql?: string;
  row_count?: number;
  rows?: Record<string, unknown>[];
  risk_free_rate?: string;
  query?: string;
  passages?: { ref?: number; fund_name: string; doc_type: string; page: number; section: string | null; text: string; source_url: string }[];
  [k: string]: unknown;
};

export type AskResponse = {
  question: string;
  answer: string;
  refusal_type: string | null;
  plan: Record<string, unknown> | null;
  citations: Citation[];
  tool_outputs: ToolOutput[];
  validation: { ok: boolean; unsupported: string[]; checked: number } | null;
  trace: string[] | null;
  errors: string[] | null;
  latency_s: number;
  llm: { provider: string; model: string; calls: number; input_tokens: number; output_tokens: number };
};

export type Position = { isin: string; instrument: string; industry: string | null; weight: number };
export type Holdings = {
  scheme_code: number; as_of: string; source_url: string; count: number; total_weight: number; top10_weight: number;
  sectors: { industry: string; weight: number }[]; positions: Position[];
};
export type CoverageRow = { scheme_code: number; scheme_name: string; amc: string; category: string; as_of: string | null; n: number | null };
export type OverlapPair = {
  a: number; b: number; overlap_pct: number; common_count: number; count_a: number; count_b: number;
  common_weight_a: number; common_weight_b: number;
  common: { isin: string; instrument: string; industry: string | null; weight_a: number; weight_b: number; overlap: number }[];
};
export type Overlap = {
  codes: number[]; missing: number[]; as_of: Record<string, string>; sources: Record<string, string>;
  counts: Record<string, number>; pairs: OverlapPair[];
};

async function get<T>(path: string, params?: Record<string, string | number | undefined>): Promise<T> {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params ?? {})) if (v !== undefined && v !== "") q.set(k, String(v));
  const res = await fetch(`/api${path}${q.size ? `?${q}` : ""}`);
  if (!res.ok) throw new Error(`${res.status} ${await res.text().catch(() => "")}`.trim());
  return res.json() as Promise<T>;
}

export const api = {
  health: () => get<Health>("/health"),
  funds: (category?: string) => get<Fund[]>("/funds", { category }),
  fund: (code: number) => get<FundDetail>(`/funds/${code}`),
  nav: (code: number, years: number) => get<NavSeries>(`/funds/${code}/nav`, { years }),
  benchmark: (name: string, years: number) => get<BenchSeries>(`/benchmarks/${encodeURIComponent(name)}`, { years }),
  metrics: (code: number, years: number) => get<MetricSet>(`/funds/${code}/metrics`, { years }),
  rolling: (code: number, years: number) => get<RollingSeries>(`/funds/${code}/rolling`, { years }),
  rollingAll: (window_years: number) => get<RollingRow[]>("/rolling", { window_years }),
  sip: (code: number, amount: number, start: string, end?: string) => get<SipResult>(`/funds/${code}/sip`, { amount, start, end }),
  holdings: (code: number) => get<Holdings>(`/funds/${code}/holdings`),
  coverage: () => get<CoverageRow[]>("/holdings/coverage"),
  overlap: (codes: number[]) => get<Overlap>("/overlap", { codes: codes.join(",") }),
  evals: () => get<EvalSummary>("/eval"),
  stats: (days = 30) => get<Stats>("/stats", { days }),
  scatter: (period_years: number, category?: string) => get<ScatterPoint[]>("/scatter", { period_years, category }),
  ask: async (question: string, signal?: AbortSignal): Promise<AskResponse> => {
    const res = await fetch("/api/ask", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ question }),
      signal,
    });
    if (!res.ok) throw new Error(`${res.status} ${await res.text().catch(() => "")}`.trim());
    return res.json();
  },
};
