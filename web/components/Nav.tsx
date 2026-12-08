"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import BrandMark from "./BrandMark";
import { api } from "@/lib/api";
import { fmtDate, useData } from "@/lib/format";

const LINKS = [
  { href: "/ask", label: "Ask" },
  { href: "/compare", label: "Compare" },
  { href: "/sip", label: "SIP" },
  { href: "/overlap", label: "Overlap" },
  { href: "/constellation", label: "Constellation" },
  { href: "/funds", label: "Funds" },
  { href: "/evals", label: "Evals" },
];

export default function Nav() {
  const path = usePathname();
  const health = useData("health", api.health);
  const ok = health.data?.status === "ok";
  return (
    <nav className="nav">
      <Link href="/" className="brand">
        <BrandMark />
        <span>
          Fund<i>Sense</i>
        </span>
      </Link>
      <div className="nav-links">
        {LINKS.map((l) => (
          <Link key={l.href} href={l.href} className={path.startsWith(l.href) ? "active" : ""}>
            {l.label}
          </Link>
        ))}
      </div>
      <div
        className="nav-status"
        title={
          health.data?.error ??
          health.error ??
          (health.data?.last_refresh ? `Last refreshed ${new Date(health.data.last_refresh).toLocaleString("en-IN")}` : "")
        }
      >
        <span className={`dot ${health.loading ? "" : ok ? "ok" : "bad"}`} />
        {health.loading
          ? "connecting"
          : ok
            ? `NAV ${fmtDate(health.data?.nav_as_of)}${health.data?.refreshing ? " · updating…" : ""}`
            : "API offline"}
      </div>
    </nav>
  );
}
