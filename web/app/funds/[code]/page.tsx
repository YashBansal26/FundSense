import { notFound } from "next/navigation";
import FundDetailClient from "@/components/FundDetailClient";

export default async function FundPage({ params }: { params: Promise<{ code: string }> }) {
  const { code } = await params;
  const n = Number(code);
  if (!Number.isInteger(n) || n <= 0) notFound();
  return <FundDetailClient code={n} />;
}
