import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { AlarmClock, Check, FileText, Loader2, Play, Plus, Sprout, Target, UserRound, Users, X, type LucideIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import type { Choice, InterviewType, Level } from "./choices";

interface Options {
  skills: string[];
  popular: string[];
  known: string[];
  max_skills: number;
  sections: { key: string; label: string; hint: string; available: boolean }[];
}

const ICONS: Record<string, LucideIcon> = {
  about: UserRound, resume: FileText, strengths: Sprout, teamwork: Users, pressure: AlarmClock, goals: Target,
};
const LEVELS: { value: Level; label: string; hint: string }[] = [
  { value: "beginner", label: "Beginner", hint: "Definitions and everyday use" },
  { value: "intermediate", label: "Intermediate", hint: "Choices, debugging and testing in real work" },
  { value: "advanced", label: "Advanced", hint: "Internals, performance and scale" },
];
const COUNTS = [3, 5, 8];

const chip = "rc-focus inline-flex cursor-pointer items-center gap-1.5 rounded-full border px-3 py-1.5 text-sm transition-colors disabled:cursor-not-allowed disabled:opacity-50";

function Pills<T extends string | number>({ name, value, options, onChange }: {
  name: string; value: T; options: { value: T; label: string; disabled?: boolean }[]; onChange: (v: T) => void;
}) {
  return (
    <div role="radiogroup" aria-label={name} className="inline-flex max-w-full flex-wrap gap-1 rounded-lg border border-line bg-sunken p-1">
      {options.map((o) => (
        <button key={o.value} type="button" role="radio" aria-checked={o.value === value} disabled={o.disabled} onClick={() => onChange(o.value)}
          className={`rc-focus cursor-pointer rounded-md px-3.5 py-1.5 text-sm font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${
            o.value === value ? "bg-surface text-ink shadow-panel" : "text-soft hover:text-ink"}`}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

function Block({ title, hint, children }: { title: string; hint?: string; children: ReactNode }) {
  return (
    <section className="space-y-3">
      <div>
        <h2 className="text-base font-semibold text-ink">{title}</h2>
        {hint && <p className="mt-0.5 text-sm text-soft">{hint}</p>}
      </div>
      {children}
    </section>
  );
}

export default function Setup({ round, busy, blocked, onStart }: {
  round: InterviewType;
  busy: boolean;
  /** An unfinished interview has to be continued or discarded first. */
  blocked: boolean;
  onStart: (choice: Choice) => void;
}) {
  const [options, setOptions] = useState<Options | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [skills, setSkills] = useState<string[]>([]);
  const [sections, setSections] = useState<string[]>([]);
  const [level, setLevel] = useState<Level>("intermediate");
  const [wanted, setWanted] = useState(5);
  const [text, setText] = useState("");
  const [note, setNote] = useState("");

  useEffect(() => {
    let on = true;
    setFailed(false);
    api.get<Options>("/video-interviews/options").then((data) => {
      if (!on) return;
      setOptions(data);
      setSections(data.sections.filter((s) => s.available && ["about", "resume", "teamwork"].includes(s.key)).map((s) => s.key));
    }).catch(() => on && setFailed(true));
    return () => { on = false; };
  }, [attempt]);

  if (failed) {
    return (
      <div role="alert" className="rounded-xl border border-line bg-surface p-5 text-sm">
        The interview choices could not be loaded.{" "}
        <button type="button" className="font-medium text-brand-ink underline" onClick={() => setAttempt((n) => n + 1)}>Try again</button>
      </div>
    );
  }
  if (!options) {
    return <p role="status" className="flex items-center gap-2 py-8 text-soft"><Loader2 size={18} className="animate-spin" /> Loading your choices...</p>;
  }

  const hr = round === "hr";
  const picked = hr ? sections.length : skills.length;
  // Every chosen skill or section gets at least one question.
  const count = wanted >= picked ? wanted : COUNTS.find((c) => c >= picked) ?? 8;
  const has = (s: string) => skills.some((x) => x.toLowerCase() === s.toLowerCase());

  const toggle = (skill: string) => {
    setNote("");
    if (has(skill)) return setSkills(skills.filter((x) => x.toLowerCase() !== skill.toLowerCase()));
    if (skills.length >= options.max_skills) return setNote(`You can practice up to ${options.max_skills} skills at a time.`);
    setSkills([...skills, skill]);
  };
  const add = () => {
    const value = text.trim().replace(/\s+/g, " ");
    if (!value) return;
    if (!/^[A-Za-z0-9.][A-Za-z0-9 .+#/&()'-]{0,39}$/.test(value)) return setNote("Write one short skill name, for example Python or Power BI.");
    const name = options.known.find((k) => k.toLowerCase() === value.toLowerCase()) ?? value;
    if (!has(name)) toggle(name);
    setText("");
  };

  const skillChips = (names: string[]) => (
    <div className="flex flex-wrap gap-2">
      {names.map((s) => {
        const on = has(s);
        return (
          <button key={s} type="button" aria-pressed={on} onClick={() => toggle(s)}
            className={`${chip} ${on ? "border-brand bg-brand-tint font-medium text-brand-ink" : "border-line-strong bg-surface text-ink hover:bg-sunken"}`}>
            {on ? <Check size={14} /> : <Plus size={14} className="text-faint" />} {s}
          </button>
        );
      })}
    </div>
  );

  const chosen = hr ? options.sections.filter((s) => sections.includes(s.key)).map((s) => s.label) : skills;
  return (
    <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_18rem]">
      <div className="min-w-0 space-y-8 rounded-xl border border-line bg-surface p-5 shadow-panel sm:p-6">
        {hr ? (
          <Block title="What should the interview cover?" hint="Pick one section or combine several.">
            <div className="grid gap-3 sm:grid-cols-2">
              {options.sections.map((s) => {
                const Icon = ICONS[s.key] ?? UserRound;
                const on = sections.includes(s.key);
                return (
                  <button key={s.key} type="button" aria-pressed={on} disabled={!s.available}
                    onClick={() => setSections(on ? sections.filter((k) => k !== s.key) : [...sections, s.key])}
                    className={`rc-focus flex cursor-pointer items-start gap-3 rounded-lg border p-4 text-left transition-colors disabled:cursor-not-allowed ${
                      on ? "border-brand bg-brand-tint" : "border-line-strong bg-surface enabled:hover:bg-sunken"}`}>
                    <Icon size={20} className={`mt-0.5 shrink-0 ${on ? "text-brand-ink" : "text-faint"}`} />
                    <span className="min-w-0 flex-1">
                      <span className="block text-sm font-semibold text-ink">{s.label}</span>
                      <span className="mt-0.5 block text-sm text-soft">{s.available ? s.hint : "Add a resume to use this section"}</span>
                    </span>
                    <span className={`grid size-5 shrink-0 place-items-center rounded border ${on ? "border-brand bg-brand text-on-brand" : "border-line-strong"}`}>
                      {on && <Check size={14} />}
                    </span>
                  </button>
                );
              })}
            </div>
            {options.sections.some((s) => !s.available) && (
              <Link to="/dashboard/resume" className="inline-block text-sm font-medium text-brand-ink underline">Add your resume</Link>
            )}
          </Block>
        ) : (
          <>
            <Block title="Which skills do you want to practice?" hint={`Choose up to ${options.max_skills}. Every question is about one of them.`}>
              <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); add(); }}>
                <input value={text} onChange={(e) => { setText(e.target.value); setNote(""); }} list="known-skills" maxLength={40}
                  aria-label="Add a skill" placeholder="Type a skill, for example Python"
                  className="rc-focus min-w-0 flex-1 rounded-lg border border-line-strong bg-surface px-3 py-2 text-sm text-ink placeholder:text-faint" />
                <datalist id="known-skills">{options.known.map((k) => <option key={k} value={k} />)}</datalist>
                <Button type="submit" variant="outline" disabled={!text.trim()} className="border-line-strong bg-surface text-ink hover:bg-sunken"><Plus size={16} /> Add</Button>
              </form>
              {note && <p role="alert" className="text-sm text-warn">{note}</p>}
              {options.skills.length > 0 && <div className="space-y-2 pt-1"><p className="text-sm font-medium text-soft">From your profile and resume</p>{skillChips(options.skills)}</div>}
              <div className="space-y-2 pt-1"><p className="text-sm font-medium text-soft">{options.skills.length > 0 ? "Other popular skills" : "Popular skills"}</p>{skillChips(options.popular)}</div>
            </Block>
            <Block title="Level" hint={LEVELS.find((l) => l.value === level)?.hint}>
              <Pills name="Level" value={level} options={LEVELS} onChange={setLevel} />
            </Block>
          </>
        )}
        <Block title="Number of questions">
          <Pills name="Number of questions" value={count} onChange={setWanted} options={COUNTS.map((c) => ({ value: c, label: String(c), disabled: c < picked }))} />
        </Block>
      </div>

      <aside className="space-y-4 rounded-xl border border-line bg-surface p-5 shadow-panel lg:sticky lg:top-20">
        <h2 className="text-base font-semibold text-ink">Your interview</h2>
        {chosen.length === 0 ? (
          <p className="text-sm text-soft">{hr ? "Choose at least one section to begin." : "Choose at least one skill to begin."}</p>
        ) : (
          <ul className="flex flex-wrap gap-2 lg:flex-col lg:gap-1.5">
            {chosen.map((name) => (
              <li key={name} className="flex items-center gap-2 text-sm text-ink">
                <Check size={15} className="shrink-0 text-good" /> <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">{name}</span>
                {!hr && <button type="button" aria-label={`Remove ${name}`} onClick={() => toggle(name)} className="rc-focus cursor-pointer rounded p-1 text-faint hover:text-ink"><X size={14} /></button>}
              </li>
            ))}
          </ul>
        )}
        <p className="border-t border-line pt-3 text-sm text-soft">
          {count} questions{hr ? "" : `, ${level} level`}. You can speak for up to 3 minutes per answer.
        </p>
        <Button disabled={busy || blocked || picked === 0} onClick={() => onStart(hr ? { sections, count } : { skills, level, count })}
          className="w-full bg-brand text-on-brand hover:bg-brand-hover">
          {busy ? <Loader2 size={16} className="animate-spin" /> : <Play size={16} />}
          {busy ? "Preparing questions..." : `Start ${hr ? "HR" : "Technical"} Interview`}
        </Button>
        <p className="text-xs text-faint">{blocked ? "Continue or discard your unfinished interview first." : "Your browser will ask for camera and microphone access."}</p>
      </aside>
    </div>
  );
}
