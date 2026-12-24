import * as TabsPrimitive from "@radix-ui/react-tabs";
import { createContext, useContext, type ComponentPropsWithoutRef, type ReactNode } from "react";
import { cn } from "@/utils";

/**
 * In-page tabs (Radix). Variants:
 *  - "pill" (default): rounded track, the active tab is a raised chip.
 *  - "segmented": full-width control with equal segments, for switching views of the same data.
 *  - "underline": text tabs over a hairline, the active tab underlined in the brand colour.
 */
type Variant = "pill" | "segmented" | "underline";
const VariantCtx = createContext<Variant>("pill");

export const Tabs = TabsPrimitive.Root;

const LIST: Record<Variant, string> = {
  pill: "mb-5 inline-flex max-w-full flex-wrap gap-1 rounded-control border border-slate-200 bg-slate-100/70 p-1",
  segmented: "mb-5 flex w-full gap-1 rounded-control border border-slate-200 bg-slate-100/70 p-1",
  underline: "mb-5 flex max-w-full gap-5 overflow-x-auto overflow-y-hidden border-b border-slate-200",
};
const TRIGGER: Record<Variant, string> = {
  pill: "h-control-sm rounded-md px-3 data-[state=active]:bg-white data-[state=active]:text-slate-900 data-[state=active]:shadow-sm",
  segmented: "h-control-sm flex-1 justify-center rounded-md px-3 data-[state=active]:bg-white data-[state=active]:text-slate-900 data-[state=active]:shadow-sm",
  underline: "relative -mb-px h-9 border-b-2 border-transparent px-0.5 data-[state=active]:border-accent-600 data-[state=active]:text-slate-900",
};

export function TabsList({ children, variant = "pill", className }: { children: ReactNode; variant?: Variant; className?: string }) {
  return (
    <VariantCtx.Provider value={variant}>
      <TabsPrimitive.List className={cn(LIST[variant], className)}>{children}</TabsPrimitive.List>
    </VariantCtx.Provider>
  );
}
export function TabsTrigger({ value, children, disabled }: { value: string; children: ReactNode; disabled?: boolean }) {
  const variant = useContext(VariantCtx);
  return (
    <TabsPrimitive.Trigger value={value} disabled={disabled}
      className={cn("inline-flex shrink-0 items-center gap-1.5 text-sm font-medium text-slate-500 transition-all duration-fast ease-standard hover:text-slate-800 disabled:pointer-events-none disabled:opacity-disabled [&_svg]:h-4 [&_svg]:w-4",
        TRIGGER[variant])}>
      {children}
    </TabsPrimitive.Trigger>
  );
}
export const TabsContent = ({ className, ...p }: ComponentPropsWithoutRef<typeof TabsPrimitive.Content>) => (
  <TabsPrimitive.Content className={cn("animate-fade-in", className)} {...p} />
);
