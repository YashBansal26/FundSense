"use client";

import { useMemo, useRef, useState } from "react";
import type { Fund } from "@/lib/api";
import { shortAmc, shortName } from "@/lib/format";

type Props = {
  funds: Fund[];
  exclude?: number[];
  onPick: (f: Fund) => void;
  placeholder?: string;
  disabled?: boolean;
};

/** Search-as-you-type fund selector (name, AMC or category). */
export default function FundPicker({ funds, exclude = [], onPick, placeholder = "Search 150 funds by name, AMC or category…", disabled }: Props) {
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const [idx, setIdx] = useState(0);
  const input = useRef<HTMLInputElement>(null);

  const results = useMemo(() => {
    const terms = q.toLowerCase().split(/\s+/).filter(Boolean);
    return funds
      .filter((f) => !exclude.includes(f.scheme_code))
      .filter((f) => {
        const hay = `${f.scheme_name} ${f.amc} ${f.category}`.toLowerCase();
        return terms.every((t) => hay.includes(t));
      })
      .slice(0, 8);
  }, [q, funds, exclude]);

  const pick = (f: Fund) => {
    onPick(f);
    setQ("");
    setIdx(0);
    input.current?.focus();
  };

  return (
    <div className="picker">
      <input
        ref={input}
        className="input"
        value={q}
        disabled={disabled}
        placeholder={disabled ? "Four funds is the limit; remove one to add another" : placeholder}
        onChange={(e) => { setQ(e.target.value); setOpen(true); setIdx(0); }}
        onFocus={() => setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 150)}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") { e.preventDefault(); setIdx((i) => Math.min(i + 1, results.length - 1)); }
          if (e.key === "ArrowUp") { e.preventDefault(); setIdx((i) => Math.max(i - 1, 0)); }
          if (e.key === "Enter" && results[idx]) { e.preventDefault(); pick(results[idx]); }
          if (e.key === "Escape") setOpen(false);
        }}
        role="combobox"
        aria-expanded={open}
        aria-controls="picker-list"
      />
      {open && q && results.length > 0 && (
        <ul className="picker-list" id="picker-list" role="listbox">
          {results.map((f, i) => (
            <li key={f.scheme_code} role="option" aria-selected={i === idx}
              className={i === idx ? "on" : ""} onMouseDown={() => pick(f)} onMouseEnter={() => setIdx(i)}>
              <span>{shortName(f.scheme_name)}</span>
              <span className="muted mono" style={{ fontSize: 11 }}>{shortAmc(f.amc)} · {f.category}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
