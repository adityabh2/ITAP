import type { ReactNode } from "react";
import { Donut } from "@/components/charts";
import { ChartCard } from "./ChartCard";

/** A doughnut in a chart card, with CSV of its slices. */
export function DonutCard({ title, subtitle, data, centerLabel, loading, csvName, emptyText, className }: {
  title: ReactNode; subtitle?: ReactNode; data: { label: string; value: number }[]; centerLabel?: string;
  loading?: boolean; csvName?: string; emptyText?: ReactNode; className?: string;
}) {
  const empty = !data.some((d) => d.value > 0);
  return (
    <ChartCard title={title} subtitle={subtitle} loading={loading} empty={empty} emptyText={emptyText} className={className} height={180}
      csv={csvName ? { name: csvName, rows: data.map((d) => ({ label: d.label, value: d.value })) } : undefined}>
      <Donut data={data} centerLabel={centerLabel} />
    </ChartCard>
  );
}
