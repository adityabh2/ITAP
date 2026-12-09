/** Kept for existing imports; renders the shared animated gradient bars. */
import { GradientBars } from "@/components/charts";

export function SimpleBars(props: { data: any[]; x: string; y: string; label: string; height?: number; horizontal?: boolean }) {
  return <GradientBars {...props} />;
}
