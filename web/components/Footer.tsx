import Link from "next/link";

export default function Footer() {
  return (
    <footer className="footer">
      <div className="wrap">
        <div className="footer-grid">
          <div style={{ maxWidth: 520 }}>
            <p style={{ margin: 0 }}>
              Data: AMFI NAV history and TER disclosures, Nifty Total Return Indices from niftyindices.com, and official
              SID/KIM documents from each AMC. Benchmarks are category-level Nifty TRI proxies.
            </p>
            <p style={{ marginTop: 10 }}>
              FundSense is a research tool, not investment advice. Mutual fund investments are subject to market risks;
              read all scheme related documents carefully.
            </p>
          </div>
          <div style={{ display: "grid", gap: 6, alignContent: "start" }}>
            <Link href="/ask">Ask a question</Link>
            <Link href="/compare">Compare funds</Link>
            <Link href="/constellation">Risk vs return</Link>
            <Link href="/funds">All funds</Link>
            <Link href="/#method">How it works</Link>
          </div>
        </div>
        <div className="big" aria-hidden="true">FundSense</div>
        <div className="legal">
          <span>© {new Date().getFullYear()} FundSense. All rights reserved.</span>
          <span>
            NAV and TER data © Association of Mutual Funds in India · Index data © NSE Indices Ltd · Scheme documents ©
            their respective AMCs
          </span>
          <span>
            Not investment advice · Mutual fund investments are subject to market risks
          </span>
        </div>
      </div>
    </footer>
  );
}
