import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { BrainCircuit, BriefcaseBusiness, ClipboardList, Code2, TrendingDown, TrendingUp, Users, Video, type LucideIcon } from "lucide-react";
import { ButtonLink, Notice, PageHeader, Panel, PanelHeader, Placeholder, Progress } from "../../components/system";
import { button } from "../../components/system/styles";
import { api } from "../../lib/api";
import { cn } from "@/lib/utils";
import { fromCoding, fromInterview, fromTest, NAME, nextStep, PAGE, scoreText, type Attempt, type Key, type Meeting } from "./practice/data";

interface Config { question_count: number; time_limit_minutes: number; allowed_question_counts?: number[] }
interface Loaded { attempts: Attempt[]; meetings: Meeting[]; applied: boolean | null; config: Partial<Record<Key, Config>>; failed: Key[] }

const icons: Record<Key, LucideIcon> = { aptitude: BrainCircuit, technical: ClipboardList, job: BriefcaseBusiness, coding: Code2, hr: Users, interview: Video };
const about: Record<Key, string> = {
  aptitude: "Quantitative, logical and verbal reasoning.",
  technical: "Python, Java, C and C++, databases, operating systems, networks, algorithms and web.",
  job: "Multiple choice questions made from a job you applied to.",
  coding: "Programming problems for a job you applied to. Your code runs against hidden test cases.",
  hr: "Choose sections such as About you, Your resume or Teamwork.",
  interview: "Choose the skills to talk about, such as Python or SQL.",
};
const groups: { title: string; text: string; keys: Key[] }[] = [
  { title: "Tests", text: "Scored as soon as you finish, by topic or problem.", keys: ["aptitude", "technical", "job", "coding"] },
  { title: "Interviews", text: "Answer aloud on camera, then read what went well and what to improve.", keys: ["hr", "interview"] },
];
const SHOWN = 6;

const day = (d: Date | null) => d?.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) ?? "";
const share = (a: Attempt) => Math.round(a.score! / a.of * 100);

/** Loads one list. A list that fails is named on the page and never counts as empty. */
async function load(): Promise<Loaded> {
  const failed: Key[] = [];
  const get = <T,>(path: string, ...keys: Key[]) => api.get<T>(path).catch((): null => { failed.push(...keys); return null; });
  const [tests, jobs, coding, video, spoken, meetings, applications, aptitude, technical] = await Promise.all([
    get<Parameters<typeof fromTest>[0][]>("/aptitude-tests", "aptitude", "technical"),
    get<Parameters<typeof fromTest>[0][]>("/mcq-assessments", "job"),
    get<Parameters<typeof fromCoding>[0][]>("/coding-tests", "coding"),
    get<Parameters<typeof fromInterview>[0][]>("/video-interviews", "hr", "interview"),
    get<Parameters<typeof fromInterview>[0][]>("/mock-interviews"),
    get<Meeting[]>("/hiring/me/interviews"),
    get<unknown[]>("/applications"),
    get<Config>("/aptitude-tests/config?practice_type=aptitude"),
    get<Config>("/aptitude-tests/config?practice_type=technical"),
  ]);
  const attempts = [
    ...(tests ?? []).map(t => fromTest(t, t.practice_type === "technical" ? "technical" : "aptitude")),
    ...(jobs ?? []).map(t => fromTest(t, "job")), ...(coding ?? []).map(fromCoding),
    ...(video ?? []).map(t => fromInterview(t)), ...(spoken ?? []).filter(t => t.status === "completed").map(t => fromInterview(t, true)),
  ].sort((a, b) => (b.at?.getTime() ?? 0) - (a.at?.getTime() ?? 0));
  return { attempts, meetings: meetings ?? [], applied: applications && applications.length > 0, config: { ...(aptitude && { aptitude }), ...(technical && { technical }) }, failed };
}

function facts(key: Key, config?: Config): string {
  if (key === "coding") return "15 minutes per problem · Python, Java or C++";
  if (key === "hr" || key === "interview") return "Up to 3 minutes per answer · Camera and microphone";
  if (!config) return "";
  const counts = config.allowed_question_counts;
  return `${counts?.length ? `${counts[0]} to ${counts[counts.length - 1]}` : config.question_count} questions · Up to ${config.time_limit_minutes} minutes`;
}

/** The last result of one kind, and how it compares with the one before. */
function Last({ mine }: { mine: Attempt[] }) {
  const scored = mine.filter(a => a.done && a.score !== null), [last, before] = scored;
  if (!last) return <p className="text-sm text-faint">Not tried yet</p>;
  const change = before ? last.score! - before.score! : 0, Icon = change > 0 ? TrendingUp : TrendingDown;
  const best = scored.reduce((a, b) => b.score! > a.score! ? b : a);
  return <div className="space-y-1.5">
    <p className="flex flex-wrap items-baseline gap-x-2 text-sm"><span className="font-semibold tabular-nums">{scoreText(last)}</span>
      {change !== 0 && <span className={cn("inline-flex items-center gap-1 text-xs", change > 0 ? "text-good" : "text-bad")}><Icon size={13} aria-hidden />{Math.abs(change)} {change > 0 ? "higher" : "lower"} than before</span>}</p>
    <Progress value={share(last)} label={`Last result, ${NAME[last.key]}`} />
    <p className="text-xs text-faint">{scored.length === 1 ? "Last result" : `Last of ${scored.length} results · best ${scoreText(best)}`}</p>
  </div>;
}

export default function MockPractice() {
  const [data, setData] = useState<Loaded | null>(null);
  const [all, setAll] = useState(false);
  const reload = useCallback(() => { setData(null); void load().then(setData); }, []);
  useEffect(() => {
    let left = false;
    void load().then(d => { if (!left) setData(d); });
    return () => { left = true; };
  }, []);

  const step = useMemo(() => data && nextStep(data.attempts, data.meetings, !!data.applied, new Date()), [data]);
  const done = data?.attempts.filter(a => a.done) ?? [];

  return <div className="max-w-5xl space-y-6" aria-busy={!data}>
    <PageHeader title="Mock Practice" text="Practise tests and interviews in your own time." />

    {!data ? <Panel className="p-5"><p role="status" className="sr-only">Loading your practice</p><Placeholder className="h-14" /></Panel>
      : data.failed.length ? <Notice tone="warn">Some results could not be loaded: {[...new Set(data.failed)].map(k => NAME[k]).join(", ")}. You can still practise. <button type="button" onClick={reload} className="rc-focus rounded font-medium underline underline-offset-4">Try again</button></Notice>
      : step && <Panel aria-labelledby="next" className="flex flex-wrap items-center justify-between gap-x-8 gap-y-4 border-l-4 border-l-sun px-5 py-5">
        <div className="min-w-0"><p className="text-xs font-medium text-faint">Next step</p>
          <h2 id="next" className="mt-1 text-xl font-semibold tracking-[-0.015em]">{step.title}</h2>
          <p className="mt-1 text-sm text-soft [overflow-wrap:anywhere]">{step.text}</p></div>
        <Link to={step.link} aria-describedby="next" className={cn(button.primary, "max-sm:w-full")}>{step.action}</Link>
      </Panel>}

    {groups.map(g => <Panel key={g.title} aria-labelledby={g.title}>
      <PanelHeader id={g.title} title={g.title} />
      <p className="px-5 text-sm text-soft">{g.text}</p>
      <ul className="mt-3 divide-y divide-line border-t border-line">{g.keys.map(key => {
        const Icon = icons[key], mine = data?.attempts.filter(a => a.key === key) ?? [], now = new Date();
        const open = mine.find(a => !a.done && (!a.ends || a.ends > now)), info = facts(key, data?.config[key]);
        const locked = data?.applied === false && !mine.length && (key === "job" || key === "coding");
        return <li key={key} className="grid items-center gap-x-6 gap-y-3 px-5 py-4 sm:grid-cols-[minmax(0,1fr)_auto] lg:grid-cols-[minmax(0,1fr)_200px_128px]">
          <div className="flex min-w-0 gap-3.5"><Icon size={20} aria-hidden className="mt-0.5 shrink-0 text-brand-ink" />
            <div className="min-w-0"><h3 className="text-[15px] font-medium tracking-normal">{NAME[key]}</h3>
              <p className="mt-0.5 text-sm text-soft">{about[key]}</p>
              {info && <p className="mt-1 text-xs text-faint">{info}</p>}</div></div>
          <div className="max-lg:order-3 max-lg:pl-[34px] sm:max-lg:col-span-2">{!data ? <Placeholder className="h-9" /> : data.failed.includes(key) ? <p className="text-sm text-faint">Results not loaded</p> : locked ? <p className="text-sm text-faint">Apply to a job first</p> : <Last mine={mine} />}</div>
          {locked ? <ButtonLink to="/dashboard/jobs" className="max-sm:ml-[34px] max-sm:justify-self-start">Browse Jobs</ButtonLink>
            : <ButtonLink to={PAGE[key]} aria-label={`${open ? "Continue" : "Start"}: ${NAME[key]}`} className="max-sm:order-4 max-sm:ml-[34px] max-sm:justify-self-start">{open ? "Continue" : "Start"}</ButtonLink>}
        </li>;
      })}</ul>
    </Panel>)}

    {done.length > 0 && <Panel aria-labelledby="results">
      <PanelHeader id="results" title="Your results" />
      <ul className="mt-2 divide-y divide-line border-t border-line">{done.slice(0, all ? undefined : SHOWN).map(a => <li key={a.link}>
        <Link to={a.link} className="rc-focus flex items-center gap-4 px-5 py-3 transition-colors hover:bg-sunken">
          <span className="min-w-0 flex-1"><span className="block text-sm font-medium">{NAME[a.key]}</span>
            <span className="mt-0.5 block text-sm text-soft [overflow-wrap:anywhere]">{a.about}</span></span>
          <span className="shrink-0 text-right"><span className="block text-sm font-semibold tabular-nums">{a.score === null ? "No score" : scoreText(a)}</span>
            <span className="mt-0.5 block text-xs text-faint">{day(a.at)}</span></span>
        </Link></li>)}</ul>
      {done.length > SHOWN && <div className="border-t border-line px-5 py-3"><button type="button" aria-expanded={all} onClick={() => setAll(!all)} className={button.text}>{all ? "Show fewer" : `Show all ${done.length} results`}</button></div>}
    </Panel>}
  </div>;
}
