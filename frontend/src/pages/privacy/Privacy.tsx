import { useEffect } from "react";
import { cn } from "@/lib/utils";
import { Brand, ThemeButton, useTitle } from "../../components/public";
import { SkipLink } from "../../components/shell";
import { ButtonLink } from "../../components/system";
import { panel } from "../../components/system/styles";
import { usePublicTheme } from "../../lib/browserTheme";
import { contact, sections, short, updated } from "./content";

const frame = "mx-auto w-full max-w-5xl px-5 sm:px-8";
const heading = "text-xl font-semibold tracking-[-0.02em]";
const link = "rc-focus rounded text-brand-ink underline underline-offset-4";

export default function Privacy() {
  const { dark, toggle } = usePublicTheme();
  useTitle("Privacy | RecruitO");
  useEffect(() => { if (!window.location.hash) window.scrollTo({ top: 0, behavior: "instant" }); }, []);
  return <div className="rc-app min-h-dvh bg-canvas text-ink">
    <SkipLink />
    <header className="border-b border-line">
      <div className={cn(frame, "flex h-16 items-center justify-between gap-2")}>
        <Brand />
        <div className="flex items-center gap-2"><ThemeButton dark={dark} toggle={toggle} /><ButtonLink to="/signin">Sign in</ButtonLink></div>
      </div>
    </header>
    <main id="content" tabIndex={-1} className={cn(frame, "py-12 outline-none sm:py-16")}>
      <h1 className="text-[34px] font-semibold leading-tight tracking-[-0.035em] sm:text-5xl">Privacy</h1>
      <p className="mt-3 text-[15px] text-soft">Last updated {updated}</p>

      <section aria-labelledby="short" className={cn(panel, "mt-8 p-6 sm:p-8")}>
        <h2 id="short" className={heading}>In short</h2>
        <ul className="mt-4 max-w-[70ch] list-disc space-y-2 pl-5 text-[15px] leading-relaxed marker:text-brand-ink">{short.map(s => <li key={s}>{s}</li>)}</ul>
      </section>

      <div className="mt-12 grid gap-x-14 lg:grid-cols-[13rem_minmax(0,1fr)]">
        <nav aria-label="On this page" className="hidden lg:block">
          <ul className="sticky top-8 -ml-2 text-sm">{[...sections, { id: "contact", title: "Contact" }].map(s =>
            <li key={s.id}><a href={"#" + s.id} className="rc-focus block rounded-lg px-2 py-1.5 text-soft transition-colors hover:text-ink">{s.title}</a></li>)}</ul>
        </nav>
        <div className="max-w-[70ch] space-y-12 text-[15px] leading-relaxed">
          {sections.map(s => <section key={s.id} aria-labelledby={s.id}>
            <h2 id={s.id} className={cn(heading, "scroll-mt-8")}>{s.title}</h2>
            {s.text && <p className="mt-3">{s.text}</p>}
            {s.points && <dl className="mt-4 divide-y divide-line border-y border-line">{s.points.map(([name, text]) =>
              <div key={name} className="grid gap-x-6 gap-y-1 py-3 sm:grid-cols-[11rem_minmax(0,1fr)]"><dt className="font-medium">{name}</dt><dd className="text-soft">{text}</dd></div>)}</dl>}
            {s.after && <p className="mt-4">{s.after}</p>}
          </section>)}
          <section aria-labelledby="contact">
            <h2 id="contact" className={cn(heading, "scroll-mt-8")}>Contact</h2>
            <p className="mt-3">{contact
              ? <>Questions or requests about your data: <a href={"mailto:" + contact} className={link}>{contact}</a></>
              : "The contact address is not set up yet."}</p>
          </section>
        </div>
      </div>
    </main>
  </div>;
}
