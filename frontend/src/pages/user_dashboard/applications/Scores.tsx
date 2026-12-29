import { Check, CircleDashed, X } from "lucide-react";
import { Placeholder, Tag } from "../../../components/system";
import { cn } from "@/lib/utils";
import { advice, atsLevel, meaningLevel, type Meaning, type Skill } from "./match";

const bar = { good: "bg-good", brand: "bg-brand", warn: "bg-warn", bad: "bg-bad", info: "bg-info", neutral: "bg-faint" };

/** One figure with its word, a bar and what it means. */
export function Score({ name, value, level, text, waiting }: { name: string; value: number | null | undefined; level: (value: number) => { word: string; tone: keyof typeof bar }; text: string; waiting?: boolean }) {
  const at = value == null ? null : level(value);
  return <div className="min-w-0">
    <p className="text-sm font-medium">{name}</p>
    {waiting ? <><Placeholder className="mt-2 h-7 w-24" /><span className="sr-only">Loading</span></>
      : <p className="mt-1 flex min-h-8 items-center gap-2.5">{at ? <><span className="font-display text-[28px] font-semibold leading-8 tabular-nums">{value}<span className="text-base text-faint">%</span></span><Tag tone={at.tone}>{at.word}</Tag></> : <span className="text-soft">Not scored</span>}</p>}
    <div aria-hidden className="mt-2 h-1.5 overflow-hidden rounded-full bg-sunken">{at && <div className={cn("h-full rounded-full transition-[width] duration-500 motion-reduce:transition-none", bar[at.tone])} style={{ width: `${value}%` }} />}</div>
    <p className="mt-2 text-xs leading-relaxed text-faint">{text}</p>
  </div>;
}

export function Scores({ ats, meaning, waiting, failed }: { ats: number | null; meaning?: Meaning; waiting: boolean; failed: boolean }) {
  return <div className="grid gap-x-10 gap-y-5 sm:grid-cols-2">
    <Score name="ATS score" value={ats} level={atsLevel} text={ats == null ? "This job names no skills, so there is nothing to check." : "How many of the job's skills your resume names."} />
    <Score name="Semantic match" value={meaning?.meaning_score} level={meaningLevel} waiting={waiting}
      text={failed ? "Could not be loaded. Reload the page to try again." : meaning?.meaning_fallback ? "The language model is not available, so only shared words were compared."
        : !waiting && meaning?.meaning_score == null ? "This job has no description, so there is nothing to compare." : "How closely the work you describe fits the job, even in other words."} />
  </div>;
}

const looks = {
  found: { icon: Check, tone: "bg-good-tint text-good", say: "found" },
  related: { icon: CircleDashed, tone: "bg-warn-tint text-warn", say: "related" },
  learning: { icon: CircleDashed, tone: "bg-warn-tint text-warn", say: "still learning" },
  missing: { icon: X, tone: "bg-sunken text-soft", say: "not found" },
};

export function SkillChips({ skills }: { skills: Skill[] }) {
  return <ul aria-label="Skills of this job" className="flex flex-wrap gap-1.5">{skills.map(s => { const { icon: Icon, tone, say } = looks[s.state]; return <li key={s.name} className={cn("inline-flex min-h-7 items-center gap-1.5 rounded-md px-2 text-[13px] font-medium", tone)}>
    <Icon size={14} strokeWidth={2.25} aria-hidden />{s.name}<span className="sr-only">, {say}</span></li>; })}</ul>;
}

const why = (s: Skill) => s.state === "missing" ? "Not found in your resume."
  : s.state === "related" ? `Not named, but your work with ${s.via} involves it. Counts half.`
  : s.state === "learning" ? "Named as something you are learning. Counts half."
  : s.listed ? "Named in a list, without where you used it." : "Named in your resume.";
const needs = { mandatory: "Required", preferred: "Nice to have", mentioned: "Mentioned" };

/** Every skill with the resume line behind it, so that the score can be checked. */
export function SkillProof({ skills }: { skills: Skill[] }) {
  const tips = advice(skills);
  return <div className="grid gap-6 lg:grid-cols-[3fr_2fr]">
    <div><h3 className="text-sm font-semibold">Skill by skill</h3>
      <ul className="mt-2 divide-y divide-line">{skills.map(s => { const { icon: Icon, tone } = looks[s.state]; return <li key={s.name} className="flex gap-3 py-3 text-sm">
        <span aria-hidden className={cn("grid size-6 shrink-0 place-items-center rounded-md", tone)}><Icon size={14} strokeWidth={2.25} /></span>
        <div className="min-w-0"><p><span className="font-medium">{s.name}</span> <span className="text-faint">· {needs[s.importance]}</span></p><p className="text-soft">{why(s)}</p>
          {s.line && <p className="mt-1 border-l-2 border-line-strong pl-2.5 text-[13px] text-faint [overflow-wrap:anywhere]">{s.line}</p>}</div></li>; })}</ul></div>
    {tips.length > 0 && <div><h3 className="text-sm font-semibold">What to do next</h3><ol className="mt-3 list-decimal space-y-2.5 pl-5 text-sm text-soft marker:text-faint">{tips.map(t => <li key={t}>{t}</li>)}</ol></div>}
  </div>;
}
