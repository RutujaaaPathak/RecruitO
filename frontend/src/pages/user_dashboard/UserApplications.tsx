import { apiDate } from "@/lib/datetime";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { ChevronDown } from "lucide-react";
import { ButtonLink, EmptyState, Initials, Notice, PageHeader, Panel, Placeholder, Tag, TextLink } from "../../components/system";
import { button, control, stateTone } from "../../components/system/styles";
import { api } from "../../lib/api";
import { cn } from "@/lib/utils";
import { verdict, type Match, type Meaning } from "./applications/match";
import { Recommendations } from "./applications/Recommendations";
import { Scores, SkillChips, SkillProof } from "./applications/Scores";
import { Timeline } from "./hiring/Timeline";
import { Submission } from "./resume/Submission";

type Application = { id: number; status: string; created_at: string; job_title: string | null; company_name: string | null };
const sorts = { newest: "Newest first", ats: "Highest ATS score", meaning: "Highest semantic match" };
const byId = <T extends { application_id: number }>(rows: T[]) => Object.fromEntries(rows.map(r => [r.application_id, r])) as Record<number, T>;
const nice = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

function Card({ app, match, matchFailed, meaning, meaningState, start, changed }: { app: Application; match?: Match; matchFailed: boolean; meaning?: Meaning; meaningState: "waiting" | "ready" | "failed"; start: boolean; changed: (status: string) => void }) {
  const [open, setOpen] = useState(start);
  const body = `application-${app.id}`;
  return <Panel aria-labelledby={`${body}-title`} className="p-5 sm:p-6">
    <div className="flex items-start gap-3.5">
      <Initials name={app.company_name || "Company"} className="size-10 rounded-lg" />
      <div className="min-w-0 flex-1"><h2 id={`${body}-title`} className="text-[17px] font-semibold leading-snug [overflow-wrap:anywhere]">{app.job_title || "Role"}</h2>
        <p className="mt-0.5 text-sm text-soft [overflow-wrap:anywhere]">{app.company_name || "Company"} · Applied {apiDate(app.created_at).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}</p></div>
      <Tag tone={stateTone[app.status] ?? "neutral"}>{nice(app.status)}</Tag>
    </div>
    <div className="mt-5 space-y-5">
      {matchFailed ? <p className="text-sm text-soft">The scores could not be loaded. Your application is not affected.</p>
        : !match ? <div className="grid gap-x-10 gap-y-5 sm:grid-cols-2"><Placeholder className="h-20" /><Placeholder className="h-20" /></div>
        : !match.has_resume ? <p className="text-sm text-soft">There is no resume to compare with this job. <TextLink to="/dashboard/resume">Add a resume</TextLink></p>
        : <><Scores ats={match.ats_score} meaning={meaning} waiting={meaningState === "waiting"} failed={meaningState === "failed"} />
          {match.skills.length > 0 && <div className="space-y-2.5"><p className="text-sm">{verdict(match.skills)}</p><SkillChips skills={match.skills} /></div>}</>}
    </div>
    <button type="button" aria-expanded={open} aria-controls={body} onClick={() => setOpen(!open)} className={cn(button.small, "mt-5")}>{open ? "Hide details" : "Details and next steps"}<ChevronDown size={14} aria-hidden className={cn("transition-transform motion-reduce:transition-none", open && "rotate-180")} /></button>
    {open && <div id={body} className="mt-5 grid gap-6 border-t border-line pt-5 [&>*]:!mt-0">
      {match?.has_resume && match.skills.length > 0 && <SkillProof skills={match.skills} />}
      {match?.has_resume && <p className="text-xs text-faint">{match.basis === "submitted" ? "Based on the resume and job description you submitted." : "This application was made before RecruitO saved submitted resumes, so your current resume is used."}</p>}
      <Timeline id={app.id} start={start} changed={changed} />
      {match?.has_resume && <Recommendations id={app.id} />}
      <Submission id={app.id} />
    </div>}
  </Panel>;
}

export default function UserApplications() {
  const [params] = useSearchParams();
  const tracked = params.has("track") ? Number(params.get("track")) : -1;
  const [apps, setApps] = useState<Application[]>();
  const [matches, setMatches] = useState<Record<number, Match>>({});
  const [meanings, setMeanings] = useState<Record<number, Meaning>>({});
  const [matchState, setMatchState] = useState<"waiting" | "ready" | "failed">("waiting");
  const [meaningState, setMeaningState] = useState<"waiting" | "ready" | "failed">("waiting");
  const [error, setError] = useState("");
  const [sort, setSort] = useState<keyof typeof sorts>("newest");
  const [status, setStatus] = useState("");

  // Three requests at the same time for the whole page. Each part appears as soon as it is there.
  useEffect(() => {
    let on = true;
    api.get<Application[]>("/applications").then(r => on && setApps(r)).catch(e => on && setError(e instanceof Error ? e.message : "Your applications could not be loaded."));
    api.get<Match[]>("/applications/matches").then(r => { if (on) { setMatches(byId(r)); setMatchState("ready"); } }).catch(() => on && setMatchState("failed"));
    api.get<Meaning[]>("/applications/matches?meaning=true").then(r => { if (on) { setMeanings(byId(r)); setMeaningState("ready"); } }).catch(() => on && setMeaningState("failed"));
    return () => { on = false; };
  }, []);

  const shown = useMemo(() => {
    const value = (a: Application) => (sort === "ats" ? matches[a.id]?.ats_score : meanings[a.id]?.meaning_score) ?? -1;
    return (apps ?? []).filter(a => !status || a.status === status)
      .sort((a, b) => Number(b.id === tracked) - Number(a.id === tracked) || (sort === "newest" ? 0 : value(b) - value(a)) || Date.parse(b.created_at) - Date.parse(a.created_at));
  }, [apps, matches, meanings, sort, status, tracked]);
  const states = [...new Set((apps ?? []).map(a => a.status))];

  return <div className="space-y-6">
    <PageHeader title="My Applications" text="Where each application stands, and how well your resume fits the job.">
      {apps && apps.length > 1 && <>
        {states.length > 1 && <select aria-label="Filter by status" className={control} value={status} onChange={e => setStatus(e.target.value)}><option value="">All statuses</option>{states.map(s => <option key={s} value={s}>{nice(s)}</option>)}</select>}
        <select aria-label="Sort applications" className={control} value={sort} onChange={e => setSort(e.target.value as keyof typeof sorts)}>{Object.entries(sorts).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></>}
    </PageHeader>
    {error && <Notice tone="bad">{error}</Notice>}
    {!apps && !error && <div role="status" className="space-y-4"><span className="sr-only">Loading applications</span>{[0, 1, 2].map(i => <Placeholder key={i} className="h-60 rounded-xl" />)}</div>}
    {apps?.length === 0 && <EmptyState title="No applications yet"><p>When you apply for a job, you can follow it here and see how your resume fits.</p><ButtonLink to="/dashboard/jobs" tone="primary" className="mt-4">Browse jobs</ButtonLink></EmptyState>}
    {apps && apps.length > 0 && <>
      <details className="text-sm text-soft"><summary className="rc-focus w-fit cursor-pointer rounded font-medium text-brand-ink">How are these scores worked out?</summary>
        <div className="mt-3 max-w-[72ch] space-y-2"><p><b className="font-medium text-ink">ATS score:</b> the share of the job's skills that your resume names. Other spellings count, such as Postgres for PostgreSQL. Required skills count most, nice-to-have ones half.</p>
          <p><b className="font-medium text-ink">Semantic match:</b> each sentence of the job is compared by meaning with the closest thing you describe in your resume. Plain skill lists are left out.</p>
          <p>These are RecruitO's own scores. Other companies' systems work differently, and neither score is a chance of being hired.</p></div></details>
      <div className="space-y-4">{shown.map(app => <Card key={app.id} app={app} match={matches[app.id]} matchFailed={matchState === "failed"} meaning={meanings[app.id]} meaningState={meaningState} start={app.id === tracked}
        changed={next => setApps(all => all?.map(a => a.id === app.id ? { ...a, status: next } : a))} />)}</div></>}
  </div>;
}
