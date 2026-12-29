import * as DialogPrimitive from "@radix-ui/react-dialog";
import { AlertTriangle, X } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { cn } from "@/utils";
import { Button, type ButtonProps } from "@/components/ui/button";

/** `dirty`: the form inside has unsaved edits, so closing (X, Esc, outside click) first asks to discard them.
 * The footer stays visible at the bottom while a long body scrolls. */
export function Dialog({ open, onOpenChange, title, description, children, footer, wide, side, dirty, icon }: {
  open: boolean; onOpenChange: (o: boolean) => void; title: string; description?: ReactNode; children: ReactNode; footer?: ReactNode; wide?: boolean; /** Opens as a full-height panel at the right edge. */ side?: boolean; dirty?: boolean; icon?: ReactNode;
}) {
  const [asking, setAsking] = useState(false);
  useEffect(() => { if (!open) setAsking(false); }, [open]);
  const change = (o: boolean) => {
    if (!o && dirty) { setAsking(true); return; }
    setAsking(false);
    onOpenChange(o);
  };
  return (
    <DialogPrimitive.Root open={open} onOpenChange={change}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-40 bg-navy-950/40 backdrop-blur-[2px] animate-fade" />
        <DialogPrimitive.Content
          // Centred with inset-x-0 + mx-auto (not a translate), so the scale-in animation can own the transform.
          className={cn("fixed z-50 flex flex-col overflow-hidden border-slate-200 bg-white shadow-overlay focus:outline-none",
            side ? "side-panel inset-y-0 right-0 w-full max-w-2xl border-l" : "inset-x-0 top-[6vh] mx-auto max-h-[88vh] w-[calc(100vw-2rem)] origin-top rounded-dialog border animate-scale-in",
            !side && (wide ? "max-w-4xl" : "max-w-lg"))}>
          <div className="dialog-head flex items-start gap-3 border-b border-slate-100 px-5 py-4">
            {icon && <span aria-hidden className="dialog-icon">{icon}</span>}
            <div className="min-w-0 flex-1">
              <DialogPrimitive.Title className="font-display text-base font-semibold tracking-tight text-slate-900">{title}</DialogPrimitive.Title>
              {description && <DialogPrimitive.Description className="mt-0.5 text-xs text-slate-500">{description}</DialogPrimitive.Description>}
            </div>
            <DialogPrimitive.Close className="rounded-control p-1 text-slate-400 transition-colors duration-fast hover:bg-slate-100 hover:text-slate-700" aria-label="Close">
              <X className="h-4 w-4" aria-hidden />
            </DialogPrimitive.Close>
          </div>
          <div className={cn("overflow-y-auto px-5 py-4", side && "flex-1")}>{children}</div>
          {asking ? (
            <div role="alertdialog" aria-label="Unsaved changes" className="flex flex-wrap items-center justify-end gap-2 border-t border-amber-200 bg-amber-50 px-5 py-3 animate-fade">
              <span className="mr-auto text-sm text-amber-900">Discard your changes?</span>
              <Button variant="secondary" size="sm" onClick={() => setAsking(false)}>Keep editing</Button>
              <Button variant="danger" size="sm" onClick={() => { setAsking(false); onOpenChange(false); }}>Discard</Button>
            </div>
          ) : footer && <div className="flex justify-end gap-2 border-t border-slate-100 bg-slate-50/50 px-5 py-3">{footer}</div>}
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}

/** Button that asks for confirmation before running an irreversible action. */
export function ConfirmButton({ children, title, message, onConfirm, variant = "secondary", size = "sm", confirmLabel = "Confirm", disabled }: {
  children: ReactNode; title: string; message: ReactNode; onConfirm: () => Promise<unknown> | void; variant?: ButtonProps["variant"]; size?: ButtonProps["size"]; confirmLabel?: string; disabled?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  return (
    <>
      {/* In a row of small buttons the dangerous one stays quiet; the question it opens is where it is red. */}
      <Button variant={variant === "danger" && size === "sm" ? "ghost" : variant} size={size} onClick={() => setOpen(true)} disabled={disabled}
        className={variant === "danger" && size === "sm" ? "text-red-700 hover:bg-red-50 hover:text-red-800" : undefined}>{children}</Button>
      <Dialog open={open} onOpenChange={setOpen} title={title}
        footer={<>
          <Button variant="secondary" onClick={() => setOpen(false)} disabled={busy}>Cancel</Button>
          <Button variant={variant === "danger" ? "danger" : "primary"} loading={busy} onClick={async () => {
            setBusy(true);
            try { await onConfirm(); setOpen(false); } finally { setBusy(false); }
          }}>{confirmLabel}</Button>
        </>}>
        <div className="flex gap-3">
          {variant === "danger" && (
            <span aria-hidden className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-red-50 text-red-600"><AlertTriangle className="h-[18px] w-[18px]" /></span>
          )}
          <div className="pt-1 text-sm leading-relaxed text-slate-600">{message}</div>
        </div>
      </Dialog>
    </>
  );
}

/** Wrap a footer "Cancel"/"Close" button in this so it goes through the dialog's unsaved-changes question. */
export const DialogClose = DialogPrimitive.Close;
