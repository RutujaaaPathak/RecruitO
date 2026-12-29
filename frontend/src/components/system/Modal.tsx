import { useRef, type ReactNode } from "react";
import { Dialog } from "radix-ui";
import { X } from "lucide-react";
import { cn } from "@/lib/utils";
import { button, heading } from "./styles";

const widths = { sm: "max-w-md", md: "max-w-xl", lg: "max-w-2xl", xl: "max-w-4xl" };

type Props = {
  title: ReactNode; text?: ReactNode; children?: ReactNode; footer?: ReactNode;
  onClose: () => void; busy?: boolean; size?: keyof typeof widths; closeLabel?: string;
};
/** One dialog for every page. A press beside it does nothing, so typed text is not lost by accident. */
export function Modal({ title, text, children, footer, onClose, busy, size = "md", closeLabel = "Close dialog" }: Props) {
  const opener = useRef(document.activeElement as HTMLElement | null);
  return <Dialog.Root open onOpenChange={open => { if (!open && !busy) onClose(); }}>
    <Dialog.Portal>
      <Dialog.Overlay className="fixed inset-0 z-40 bg-black/50" />
      <Dialog.Content {...(text ? {} : { "aria-describedby": undefined })} onInteractOutside={e => e.preventDefault()}
        onCloseAutoFocus={e => { e.preventDefault(); opener.current?.focus(); }}
        className={cn("rc-app fixed left-1/2 top-1/2 z-50 flex max-h-[min(90dvh,900px)] w-[calc(100vw-2rem)] -translate-x-1/2 -translate-y-1/2 flex-col rounded-xl border border-line-strong bg-surface text-ink shadow-xl outline-none", widths[size])}>
        <div className="flex shrink-0 items-start justify-between gap-4 px-5 pb-3 pt-4">
          <div className="min-w-0"><Dialog.Title className={heading + " [overflow-wrap:anywhere]"}>{title}</Dialog.Title>
            {text && <Dialog.Description className="mt-1 text-sm text-soft">{text}</Dialog.Description>}</div>
          <Dialog.Close aria-label={closeLabel} disabled={busy} className={button.icon + " -mr-2 -mt-1"}><X size={18} aria-hidden /></Dialog.Close>
        </div>
        {children && <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-5 pb-5 pt-1">{children}</div>}
        {footer && <div className="flex shrink-0 flex-wrap items-center justify-end gap-2 border-t border-line px-5 py-3.5">{footer}</div>}
      </Dialog.Content>
    </Dialog.Portal>
  </Dialog.Root>;
}

/** Asks before something is deleted. */
export function ConfirmDelete({ title, children, onClose, onConfirm, busy, confirm, working, disabled }: { title: string; children: ReactNode; onClose: () => void; onConfirm: () => void; busy?: boolean; disabled?: boolean; confirm: string; working: string }) {
  return <Modal size="sm" title={title} onClose={onClose} busy={busy} footer={<>
    <button type="button" className={button.secondary} disabled={busy} onClick={onClose}>Cancel</button>
    <button type="button" className={button.danger} disabled={busy || disabled} onClick={onConfirm}>{busy ? working : confirm}</button>
  </>}><div className="space-y-3 text-sm text-soft">{children}</div></Modal>;
}
