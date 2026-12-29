import { useState } from "react";
import { Check } from "lucide-react";
import { Link } from "react-router-dom";
import { cn } from "@/lib/utils";
import { Brand, ProductShot, ThemeButton, useTitle, type Side } from "../../components/public";
import { SkipLink } from "../../components/shell";
import { ButtonLink } from "../../components/system";
import { panel } from "../../components/system/styles";
import { usePublicTheme } from "../../lib/browserTheme";
import { pricingPlans } from "../../utils/pricing-plan";
import { learning, sections, steps, values } from "./content";

const frame = "mx-auto w-full max-w-6xl px-5 sm:px-8";
const title = "text-[28px] font-semibold leading-[1.15] tracking-[-0.03em] sm:text-[34px]";
const lead = "mt-3 max-w-[58ch] text-base text-soft";
const big = "!min-h-11 !px-5 !text-[15px]";

function Preview({ dark }: { dark: boolean }) {
  const [side, setSide] = useState<Side>("company");
  return <figure className="mt-12 sm:mt-14">
    <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
      <div role="group" aria-label="Show the dashboard for" className="inline-flex rounded-lg bg-sunken p-1">
        {([["company", "For companies"], ["candidate", "For candidates"]] as const).map(([value, name]) =>
          <button key={value} type="button" aria-pressed={side === value} onClick={() => setSide(value)}
            className={cn("rc-focus min-h-9 rounded-md px-3 text-sm font-medium transition-colors sm:min-h-8", side === value ? "bg-surface text-ink shadow-panel" : "text-soft hover:text-ink")}>{name}</button>)}
      </div>
      <figcaption className="text-xs text-soft">Shown with sample data</figcaption>
    </div>
    <div className="overflow-hidden rounded-xl border border-line-strong bg-surface shadow-xl shadow-black/5"><ProductShot side={side} dark={dark} /></div>
  </figure>;
}

export default function Landing() {
  const { dark, toggle } = usePublicTheme();
  useTitle("RecruitO");
  return <div className="rc-app min-h-dvh bg-canvas text-ink">
    <SkipLink />
    <header className="sticky top-0 z-30 border-b border-line bg-canvas">
      <div className={cn(frame, "flex h-16 items-center gap-2")}>
        <Brand />
        <nav aria-label="Sections" className="ml-8 hidden gap-1 md:flex">{sections.map(s =>
          <a key={s.href} href={s.href} className="rc-focus rounded-lg px-3 py-2 text-sm text-soft transition-colors hover:text-ink">{s.text}</a>)}</nav>
        <div className="ml-auto flex items-center gap-2">
          <ThemeButton dark={dark} toggle={toggle} />
          <ButtonLink to="/signin">Sign in</ButtonLink>
          <ButtonLink to="/signup" tone="primary" className="hidden sm:inline-flex">Create account</ButtonLink>
        </div>
      </div>
    </header>

    <main id="content" tabIndex={-1} className="outline-none">
      <section className={cn(frame, "pt-12 sm:pt-20")}>
        <div className="grid items-end gap-x-12 gap-y-6 lg:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
          <h1 className="text-[42px] font-semibold leading-[1.02] tracking-[-0.045em] [text-wrap:balance] sm:text-6xl">A smarter way to hire and get hired</h1>
          <div>
            <p className="max-w-[46ch] text-[17px] leading-relaxed text-soft">RecruitO compares resumes with job requirements, shows which skills are missing, and carries both sides from assessment to offer.</p>
            <div className="mt-6 flex flex-wrap gap-2">
              <ButtonLink to="/signup" tone="primary" className={big}>Find a job</ButtonLink>
              <ButtonLink to="/signup?role=company" className={big}>Hire with RecruitO</ButtonLink>
            </div>
          </div>
        </div>
        <Preview dark={dark} />
      </section>

      <section id="services" className={cn(frame, "scroll-mt-16 pt-24 sm:pt-32")}>
        <h2 className={title}>One process, seen from both sides</h2>
        <p className={lead}>Every step a company takes has its counterpart for the candidate, so neither side has to guess what happens next.</p>
        <div role="table" aria-label="The hiring process for candidates and companies" className="mt-10 border-t border-line-strong text-[15px]">
          <div role="rowgroup" className="hidden sm:block"><div role="row" className="grid grid-cols-[8rem_1fr_1fr] gap-x-8 border-b border-line py-3 text-sm text-faint">
            <span role="columnheader">Step</span><span role="columnheader">For candidates</span><span role="columnheader">For companies</span></div></div>
          <div role="rowgroup">{steps.map(s => <div role="row" key={s.name} className="grid gap-x-8 gap-y-3 border-b border-line py-5 sm:grid-cols-[8rem_1fr_1fr] sm:py-6">
            <h3 role="rowheader" className="text-lg font-semibold leading-snug tracking-[-0.02em] sm:text-base">{s.name}</h3>
            <p role="cell" className="max-w-[40ch]"><span aria-hidden className="block text-sm text-faint sm:hidden">For candidates</span>{s.candidate}</p>
            <p role="cell" className="max-w-[40ch]"><span aria-hidden className="block text-sm text-faint sm:hidden">For companies</span>{s.company}</p>
          </div>)}</div>
        </div>
      </section>

      <section className={cn(frame, "pt-24 sm:pt-32")}>
        <div className="grid gap-x-16 gap-y-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]">
          <div><h2 className={title}>When a skill is missing, work on it</h2>
            <p className={lead}>A gap is only useful if you can do something about it. Candidates get four ways to close one.</p></div>
          <dl className="grid gap-x-10 gap-y-8 sm:grid-cols-2">{learning.map(l => <div key={l.name}>
            <dt className="font-semibold tracking-[-0.01em]">{l.name}</dt><dd className="mt-1.5 text-[15px] text-soft">{l.text}</dd></div>)}</dl>
        </div>
      </section>

      <section id="about-us" className="mt-24 scroll-mt-16 border-y border-line bg-brand-tint sm:mt-32">
        <div className={cn(frame, "grid gap-x-16 gap-y-10 py-16 sm:py-24 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]")}>
          <div><h2 className={title}>People decide. RecruitO explains.</h2>
            <p className={lead}>A match score compares a resume with a job. It comes with its reasons, and it is not the chance of being hired.</p></div>
          <div>
            <dl className="space-y-8">{values.map(v => <div key={v.name}>
              <dt className="font-semibold tracking-[-0.01em]">{v.name}</dt><dd className="mt-1.5 max-w-[60ch] text-[17px] leading-relaxed text-soft">{v.text}</dd></div>)}</dl>
            <p className="mt-8 text-[15px] text-soft">For startups, tech companies, recruitment agencies, hiring managers and fresh graduates.</p>
          </div>
        </div>
      </section>

      <section id="pricing" className={cn(frame, "scroll-mt-16 pt-24 sm:pt-28")}>
        <h2 className={title}>Pricing</h2>
        <p className={lead}>RecruitO is free to use today, for candidates and companies. Paid plans will come later.</p>
        <div className="mt-10 grid gap-6 md:grid-cols-3">{pricingPlans.map(plan =>
          <section key={plan.title} aria-label={plan.title} className={cn(panel, "flex flex-col p-6")}>
            <h3 className="text-[15px] font-semibold">{plan.title}</h3>
            <p className={cn("mt-3 text-[28px] font-semibold tracking-[-0.03em]", plan.soon && "text-soft")}>{plan.price}</p>
            <ul className="mb-8 mt-6 flex-1 space-y-2.5 text-sm text-soft">{plan.features.map(f => <li key={f} className="flex gap-2.5"><Check size={16} aria-hidden className="mt-0.5 shrink-0 text-brand-ink" />{f}</li>)}</ul>
            {plan.soon ? <p className="flex min-h-10 items-center text-sm text-soft">Not on sale yet</p>
              : <ButtonLink to="/signup" aria-label={`Create account: ${plan.title}`} className="w-full">Create account</ButtonLink>}
          </section>)}</div>
      </section>

      <section className={cn(frame, "py-24 sm:py-32")}>
        <h2 className="max-w-[18ch] text-[34px] font-semibold leading-[1.08] tracking-[-0.035em] sm:text-5xl">Start your hiring journey with RecruitO</h2>
        <div className="mt-8 flex flex-wrap gap-2">
          <ButtonLink to="/signup" tone="primary" className={big}>Create account</ButtonLink>
          <ButtonLink to="/signin" className={big}>Sign in</ButtonLink>
        </div>
      </section>
    </main>

    <footer className="border-t border-line">
      <div className={cn(frame, "flex flex-wrap items-center justify-between gap-x-8 gap-y-3 py-8")}>
        <Brand />
        <ul className="-mx-2 flex flex-wrap text-sm">{sections.map(s => <li key={s.href}><a href={s.href} className="rc-focus inline-block rounded-lg px-2 py-2 text-soft transition-colors hover:text-ink">{s.text}</a></li>)}
          <li><Link to="/privacy" className="rc-focus inline-block rounded-lg px-2 py-2 text-soft transition-colors hover:text-ink">Privacy</Link></li></ul>
      </div>
    </footer>
  </div>;
}
