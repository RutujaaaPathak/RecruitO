import { useEffect, useRef, type ComponentProps, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { ArrowLeft, X } from "lucide-react";
import { cn, initialsOf } from "@/lib/utils";
import { button, tones, type Tone } from "./styles";

export type { Tone };

/** A framed area. The only container with a border, so frames are never nested. */
export function Panel({ className, ...props }: ComponentProps<"section">) {
  return <section className={cn("rounded-xl border border-line bg-surface text-ink shadow-panel", className)} {...props} />;
}

export function PanelHeader({ title, children, id }: { title: string; children?: ReactNode; id?: string }) {
  return <div className="flex min-h-12 items-center justify-between gap-4 px-5 pt-3">
    <h2 id={id} className="text-[15px] font-semibold tracking-normal">{title}</h2>
    {children}
  </div>;
}

export function PageHeader({ title, text, children }: { title: string; text?: ReactNode; children?: ReactNode }) {
  return <header className="flex flex-wrap items-end justify-between gap-x-6 gap-y-4">
    <div className="min-w-0">
      <h1 className="text-[26px] font-semibold leading-tight tracking-[-0.015em] text-ink [overflow-wrap:anywhere]">{title}</h1>
      {text && <p className="mt-1.5 max-w-[60ch] text-[15px] text-soft [overflow-wrap:anywhere]">{text}</p>}
    </div>
    {children && <div className="flex flex-wrap gap-2">{children}</div>}
  </header>;
}

/** A link that looks like a button. Use it whenever a press opens another page. */
export function ButtonLink({ tone = "secondary", className, ...props }: ComponentProps<typeof Link> & { tone?: "primary" | "secondary" }) {
  return <Link className={cn(button[tone], className)} {...props} />;
}

export function TextLink({ className, ...props }: ComponentProps<typeof Link>) {
  return <Link className={cn("rc-focus rounded text-sm font-medium text-brand-ink underline-offset-4 hover:underline", className)} {...props} />;
}

/** A state in words. The color only supports the word. */
export function Tag({ tone = "neutral", children }: { tone?: Tone; children: ReactNode }) {
  return <span className={cn("inline-flex h-6 shrink-0 items-center whitespace-nowrap rounded-md px-2 text-xs font-medium", tones[tone])}>{children}</span>;
}

export function Progress({ value, label }: { value: number; label: string }) {
  return <div role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={value} className="h-1.5 overflow-hidden rounded-full bg-sunken">
    <div className="h-full rounded-full bg-brand transition-[width] duration-300 motion-reduce:transition-none" style={{ width: `${value}%` }} />
  </div>;
}

/** Holds the place of content that is loading. */
export function Placeholder({ className }: { className?: string }) {
  return <div aria-hidden className={cn("rounded-md bg-sunken motion-safe:animate-pulse", className)} />;
}

export function Initials({ name, className }: { name: string | null; className?: string }) {
  const letters = initialsOf(name);
  return <span aria-hidden className={cn("grid size-8 shrink-0 place-items-center rounded-full bg-brand-tint text-xs font-semibold text-brand-ink", className)}>{letters}</span>;
}

/** Goes back to the list a page belongs to. */
export function BackButton({ children, onClick }: { children: ReactNode; onClick: () => void }) {
  return <button type="button" onClick={onClick} className="rc-focus -ml-1 inline-flex min-h-9 items-center gap-1.5 rounded-lg px-1 text-sm text-soft transition-colors hover:text-ink"><ArrowLeft size={16} aria-hidden />{children}</button>;
}

/** The result of an action, or something to know before the next one. */
export function Notice({ tone = "info", children, onDismiss, dismissLabel = "Dismiss message", className }: { tone?: "info" | "good" | "warn" | "bad"; children: ReactNode; onDismiss?: () => void; dismissLabel?: string; className?: string }) {
  return <div role={tone === "bad" ? "alert" : "status"} className={cn("flex items-start justify-between gap-3 rounded-lg px-4 py-3 text-sm", tones[tone], className)}>
    <div className="min-w-0 [overflow-wrap:anywhere]">{children}</div>
    {onDismiss && <button type="button" onClick={onDismiss} aria-label={dismissLabel} className="rc-focus shrink-0 rounded p-0.5"><X size={16} aria-hidden /></button>}
  </div>;
}

/** The sections of one page. The open one stays in view when the row is wider than a phone. */
export function Tabs({ label, items, active, go }: { label: string; items: readonly (readonly [string, string])[]; active: string; go: (id: string) => void }) {
  const row = useRef<HTMLElement>(null);
  useEffect(() => {
    const nav = row.current, now = nav?.querySelector<HTMLElement>("[aria-current]");
    if (nav && now) nav.scrollLeft = now.offsetLeft - nav.offsetLeft - (nav.clientWidth - now.offsetWidth) / 2;
  }, [active]);
  return <nav ref={row} aria-label={label} className="flex gap-5 overflow-x-auto border-b border-line">{items.map(([id, name]) => <button key={id} type="button" aria-current={active === id ? "page" : undefined} onClick={() => go(id)}
    className={cn("rc-focus -mb-px min-h-11 shrink-0 whitespace-nowrap rounded-t border-b-2 px-0.5 text-sm font-medium transition-colors", active === id ? "border-brand text-ink" : "border-transparent text-soft hover:text-ink")}>{name}</button>)}</nav>;
}

/** Named facts, for example of a job or an assessment. */
export function Facts({ items, className }: { items: [ReactNode, ReactNode][]; className?: string }) {
  return <dl className={cn("grid gap-x-8 gap-y-4 text-sm sm:grid-cols-2 lg:grid-cols-3", className)}>{items.map(([name, value], i) => <div key={i} className="min-w-0"><dt className="text-faint">{name}</dt><dd className="mt-1 font-medium text-ink [overflow-wrap:anywhere]">{value}</dd></div>)}</dl>;
}

export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return <Panel className="px-5 py-12 text-center"><p className="font-medium">{title}</p>{children && <div className="mx-auto mt-1.5 max-w-[48ch] text-sm text-soft">{children}</div>}</Panel>;
}
