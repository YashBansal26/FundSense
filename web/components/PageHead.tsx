import type { ReactNode } from "react";

export type RailItem = { label: string; value?: ReactNode; tone?: "up" | "down" | "lime" };

/** Shared page header: a numbered section mark, the headline, and an optional rail of live figures on the right. */
export default function PageHead({ index, eyebrow, title, lede, rail, children }: {
  index: string;
  eyebrow: string;
  title: ReactNode;
  lede?: ReactNode;
  rail?: RailItem[];
  children?: ReactNode;
}) {
  return (
    <header className="phead">
      <span className="phead-index serif" aria-hidden="true">{index}</span>
      <div className="phead-main">
        <p className="eyebrow rise"><b>●</b> {eyebrow}</p>
        <h1 className="h2 rise d1">{title}</h1>
        {lede && <p className="lede rise d2">{lede}</p>}
        {children}
      </div>
      {rail && (
        <dl className="rail rise d2">
          {rail.map((r) => (
            <div key={r.label} className="rail-item">
              <dt>{r.label}</dt>
              <dd className={`serif ${r.tone ?? ""}`}>{r.value ?? <span className="skeleton" style={{ display: "inline-block", width: 70, height: 30 }} />}</dd>
            </div>
          ))}
        </dl>
      )}
    </header>
  );
}

export function median(xs: (number | null | undefined)[]) {
  const v = xs.filter((x): x is number => x != null && !Number.isNaN(x)).sort((a, b) => a - b);
  if (!v.length) return null;
  const m = Math.floor(v.length / 2);
  return v.length % 2 ? v[m] : (v[m - 1] + v[m]) / 2;
}
