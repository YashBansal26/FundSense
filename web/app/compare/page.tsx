import { Suspense } from "react";
import CompareClient from "@/components/compare/CompareClient";

export const metadata = { title: "Compare funds" };

export default function ComparePage() {
  return (
    <Suspense>
      <CompareClient />
    </Suspense>
  );
}
