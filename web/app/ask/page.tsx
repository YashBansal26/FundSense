import { Suspense } from "react";
import AskClient from "@/components/ask/AskClient";

export const metadata = { title: "Ask" };

export default function AskPage() {
  return (
    <Suspense>
      <AskClient />
    </Suspense>
  );
}
