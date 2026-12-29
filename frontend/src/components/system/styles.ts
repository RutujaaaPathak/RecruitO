import { cn } from "@/lib/utils";

/* Class names for native controls, so a form or table looks the same on every page. */
const base = "rc-focus inline-flex items-center justify-center gap-2 rounded-lg text-sm font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50";
const size = "min-h-10 px-4 py-1.5 sm:min-h-9 sm:px-3.5";
export const button = {
  primary: cn(base, size, "bg-brand text-on-brand hover:bg-brand-hover"),
  secondary: cn(base, size, "border border-line-strong bg-surface text-ink hover:bg-sunken"),
  danger: cn(base, size, "bg-[#b3283c] text-white hover:bg-[#97202f]"),
  /** Opens a confirmation. The solid one carries it out. */
  dangerOutline: cn(base, size, "border border-line-strong bg-surface text-bad hover:border-bad/40 hover:bg-bad-tint"),
  small: cn(base, "min-h-9 border border-line-strong bg-surface px-2.5 text-xs text-ink hover:bg-sunken sm:min-h-8"),
  text: "rc-focus inline-flex items-center gap-1.5 rounded text-sm font-medium text-brand-ink underline-offset-4 hover:underline disabled:cursor-not-allowed disabled:opacity-50",
  icon: "rc-focus grid size-9 shrink-0 place-items-center rounded-lg text-soft transition-colors hover:bg-sunken hover:text-ink disabled:cursor-not-allowed disabled:opacity-40 sm:size-8",
};

/** A native control as wide as its content, for example in a filter row. */
export const control = "rc-focus min-w-0 rounded-lg border border-line-strong bg-surface px-3 py-2 text-sm text-ink placeholder:text-faint disabled:opacity-60";
export const field = "block w-full " + control;
export const label = "mb-1.5 block text-sm font-medium text-ink";
export const check = "size-4 shrink-0 accent-brand";
export const badge = "inline-flex min-h-6 shrink-0 items-center gap-1 whitespace-nowrap rounded-md px-2 text-xs font-medium";
export const chip = "rounded-md bg-sunken px-2 py-1 text-xs text-soft";
export const panel = "rounded-xl border border-line bg-surface text-ink shadow-panel";
export const heading = "text-[15px] font-semibold tracking-normal text-ink";
export const number = "grid size-7 shrink-0 place-items-center rounded-md bg-sunken text-xs font-semibold text-soft tabular-nums";

/** Tables scroll sideways inside their panel. */
export const table = {
  frame: "overflow-x-auto",
  root: "w-full min-w-[640px] text-left text-sm",
  head: "border-b border-line text-xs font-medium text-faint",
  th: "whitespace-nowrap px-5 py-3 font-medium",
  row: "border-b border-line transition-colors last:border-0 hover:bg-sunken/60",
  td: "px-5 py-3.5 text-soft",
};

export const tones = {
  neutral: "bg-sunken text-soft",
  brand: "bg-brand-tint text-brand-ink",
  info: "bg-info-tint text-info",
  good: "bg-good-tint text-good",
  warn: "bg-warn-tint text-warn",
  bad: "bg-bad-tint text-bad",
};
export type Tone = keyof typeof tones;

/** The state of an application or interview. */
export const stateTone: Record<string, Tone> = { applied: "neutral", shortlisted: "brand", interviewed: "info", accepted: "good", rejected: "bad", withdrawn: "neutral", scheduled: "info", completed: "good", cancelled: "bad" };
