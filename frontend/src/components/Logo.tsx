import { useId } from "react";
import { cn } from "@/lib/utils";

/** The RecruitO logo. The round part of the R is the O: a golden ring that, with the leg, is also a looking glass.
 *  Set only the font size. The gold stays, the rest takes the text color of the theme. */
export default function Logo({ className }: { className?: string }) {
  const id = useId().replace(/:/g, "");
  return <span aria-hidden className={cn("inline-flex items-center gap-[.3em] text-[28px] leading-none", className)}>
    <svg viewBox="4 3 57 58" className="size-[1em] shrink-0">
      <mask id={id} maskUnits="userSpaceOnUse" x="0" y="0" width="64" height="64"><path fill="#fff" d="M0 0h64v64H0z" /><circle cx="37" cy="24.5" r="24" /></mask>
      <g fill="currentColor" mask={`url(#${id})`}>
        <path d="M5 8.5A4.5 4.5 0 0 1 9.5 4H37V25H18V55.5A4.5 4.5 0 0 1 13.5 60H9.5A4.5 4.5 0 0 1 5 55.5Z" />
        <path d="M34 36H46.5L59.3 56.2A2.5 2.5 0 0 1 57.2 60H47.2A4 4 0 0 1 43.8 58.1Z" />
      </g>
      <circle cx="37" cy="24.5" r="14.5" fill="none" stroke="var(--color-sun)" strokeWidth="12" />
    </svg>
    <span className="whitespace-nowrap font-display text-[.82em] font-bold tracking-[-0.02em]">RecruitO</span>
  </span>;
}
