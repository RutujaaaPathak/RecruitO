import { useEffect, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Moon, Sun } from "lucide-react";
import { cn } from "@/lib/utils";
import { usePublicTheme } from "../../lib/browserTheme";
import { sweep } from "../../lib/sweep";
import Logo from "../Logo";
import { SkipLink, square } from "../shell";

/* Parts of the pages that are open to everyone: landing, sign in, sign up and password reset. */
export type Side = "candidate" | "company";

export const Brand = () => <Link to="/" aria-label="RecruitO home" className="rc-focus flex items-center gap-2 rounded-md">
  <Logo className="sm:text-[32px]" />
</Link>;

export function ThemeButton({ dark, toggle }: { dark: boolean; toggle: () => void }) {
  const name = dark ? "Use light theme" : "Use dark theme";
  return <button type="button" onClick={e => sweep(e.currentTarget, toggle)} aria-label={name} title={name} className={square}>
    {dark ? <Sun size={18} strokeWidth={1.75} aria-hidden /> : <Moon size={18} strokeWidth={1.75} aria-hidden />}
  </button>;
}

export function useTitle(title: string) {
  useEffect(() => { document.title = title; }, [title]);
}

const alt = {
  candidate: "Candidate dashboard with applications by stage, a list of what to do next and profile strength.",
  company: "Company dashboard with open jobs, applicants per week and a list of what needs attention.",
};
/** A screenshot of the product with sample data, in the theme of the page. */
export function ProductShot({ side, dark, wide, className }: { side: Side; dark: boolean; wide?: boolean; className?: string }) {
  const src = (size: string) => `/product/${side}-${size}-${dark ? "dark" : "light"}.webp`;
  return <picture>
    {!wide && <source media="(max-width: 639px)" srcSet={src("small")} width={780} height={1120} />}
    <img src={src("wide")} alt={alt[side]} width={2040} height={1275} className={cn("block h-auto w-full", className)} />
  </picture>;
}

/** The form stands on the left, the product beside it on wide screens. */
export function AuthPage({ title, text, tab, side, caption, children }: { title: string; text: string; tab: string; side: Side; caption: string; children: ReactNode }) {
  const { dark, toggle } = usePublicTheme();
  useTitle(`${tab} | RecruitO`);
  return <div className="rc-app grid min-h-dvh bg-canvas text-ink lg:grid-cols-[minmax(28rem,1fr)_minmax(0,1.1fr)]">
    <SkipLink />
    <div className="flex min-w-0 flex-col">
      <header className="flex h-16 items-center justify-between px-5 sm:px-8"><Brand /><ThemeButton dark={dark} toggle={toggle} /></header>
      <main id="content" tabIndex={-1} className="flex flex-1 flex-col justify-center px-5 pb-16 pt-6 outline-none sm:px-8">
        <div className="mx-auto w-full max-w-[25rem]">
          <h1 className="text-[26px] font-semibold leading-tight tracking-[-0.025em]">{title}</h1>
          <p className="mt-1.5 text-[15px] text-soft">{text}</p>
          {children}
        </div>
      </main>
    </div>
    <aside className="relative hidden overflow-hidden border-l border-line bg-brand-tint lg:block">
      <div className="sticky top-0 flex h-dvh flex-col justify-center gap-8 py-12 pl-14">
        <p className="max-w-[24ch] pr-10 text-[26px] font-semibold leading-tight tracking-[-0.025em]">{caption}</p>
        {/* The right side of the picture runs out of the page on purpose. */}
        <figure className="w-[62rem]">
          <div className="overflow-hidden rounded-xl border border-line-strong bg-surface shadow-xl shadow-black/10"><ProductShot side={side} dark={dark} wide /></div>
          <figcaption className="mt-3 text-xs text-soft">Shown with sample data</figcaption>
        </figure>
      </div>
    </aside>
  </div>;
}
