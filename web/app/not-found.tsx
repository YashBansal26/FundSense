import Link from "next/link";

export default function NotFound() {
  return (
    <div className="wrap" style={{ padding: "120px 0", display: "grid", gap: 18, justifyItems: "start" }}>
      <p className="eyebrow"><b>●</b> 404</p>
      <h1 className="h2">This star <em>isn&rsquo;t in our sky.</em></h1>
      <Link href="/funds" className="btn">Browse all funds →</Link>
    </div>
  );
}
