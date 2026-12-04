import { Suspense } from "react";
import OverlapClient from "@/components/OverlapClient";

export const metadata = { title: "Portfolio overlap" };

export default function OverlapPage() {
  return (
    <Suspense>
      <OverlapClient />
    </Suspense>
  );
}
