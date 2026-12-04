import { Suspense } from "react";
import SipClient from "@/components/sip/SipClient";

export const metadata = { title: "SIP backtest" };

export default function SipPage() {
  return (
    <Suspense>
      <SipClient />
    </Suspense>
  );
}
