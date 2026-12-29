import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { CalendarClock, ChevronRight, ClipboardCheck, FolderGit2, Handshake, Mail, Route, type LucideIcon } from "lucide-react";
import { Panel, PanelHeader, Placeholder } from "../../../components/system";
import { api } from "../../../lib/api";
import { parseApiDate } from "../../../lib/datetime";
import type { Goal, Plan, Version } from "../roadmap/types";

/** `urgent` items wait for the candidate's answer or have a time limit. */
type Step = { key: string; icon: LucideIcon; title: string; note: string; path: string; urgent?: boolean };
type Job = { title: string };
type Meeting = { id: number; status: string; response: string; scheduled_at: string | null; job_title: string | null; company_name: string | null };
type Offer = { id: number; status: string; expires: string | null; job: Job; company: string };
type Invitation = { id: number; status: string; expires: string; job: Job; company: { name: string } };
type Joining = { application: number; status: string; job: string; company: string; items: { side: string; status: string }[] };
type Test = { assessment_id: number; title: string; company_name: string; status: string; ends_at: string | null; unavailable_reason: string | null };
type Project = { id: number; title: string; status: string; next: string | null };

const at = (path: string) => "/dashboard" + path;
const time = (value: string | null) => parseApiDate(value)?.toLocaleString(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
const by = (value: string | null) => time(value) ? `, by ${time(value)}` : "";

/** Each source is read on its own, so one that fails does not hide the others. */
const sources: (() => Promise<Step[]>)[] = [
  async () => (await api.get<Offer[]>("/hiring/me/offers")).filter(o => o.status === "issued")
    .map(o => ({ key: "o" + o.id, icon: Handshake, title: "Answer your job offer", note: `${o.job.title}, ${o.company}${by(o.expires)}`, path: at("/offers?id=" + o.id), urgent: true })),
  async () => (await api.get<Meeting[]>("/interviews")).filter(i => i.status === "scheduled" && (parseApiDate(i.scheduled_at)?.getTime() ?? 0) > Date.now())
    .map(i => ({ key: "i" + i.id, icon: CalendarClock, title: i.response === "accepted" ? "Prepare for your interview" : "Answer your interview time", note: [i.job_title, i.company_name, time(i.scheduled_at)].filter(Boolean).join(", "), path: at("/interview"), urgent: true })),
  async () => (await api.get<Test[]>("/me/assessments")).filter(a => a.status === "in_progress" || a.status === "assigned" && !a.unavailable_reason)
    .map(a => ({ key: "a" + a.assessment_id, icon: ClipboardCheck, title: a.status === "assigned" ? "Take a company assessment" : "Finish your assessment", note: `${a.title}, ${a.company_name}${by(a.ends_at)}`, path: at("/company-assessments"), urgent: true })),
  async () => (await api.get<Invitation[]>("/hiring/me/invitations")).filter(i => i.status === "pending")
    .map(i => ({ key: "v" + i.id, icon: Mail, title: "Answer a company invitation", note: `${i.job.title}, ${i.company.name}${by(i.expires)}`, path: at("/invitations?id=" + i.id), urgent: true })),
  async () => (await api.get<Joining[]>("/hiring/me/joining")).filter(j => !["joined", "withdrawn"].includes(j.status)).flatMap(j => {
    const left = j.items.filter(i => i.side === "candidate" && i.status === "open").length;
    return left ? [{ key: "j" + j.application, icon: Handshake, title: "Finish your joining steps", note: `${left} left for ${j.job}, ${j.company}`, path: at("/offers?view=joining"), urgent: true }] : [];
  }),
  async () => {
    const goal = (await api.get<Goal[]>("/career/goals")).find(g => !g.archived);
    if (!goal) return [{ key: "goal", icon: Route, title: "Set a career goal", note: "Get a study plan for the job you want", path: at("/career-roadmap") }];
    const base = `/career/goals/${goal.id}/plans`, [newest] = await api.get<Version[]>(base);
    if (!newest) return [{ key: "goal", icon: Route, title: "Generate your roadmap", note: `Your goal is ${goal.role}`, path: at("/career-roadmap?goal=" + goal.id) }];
    const plan = await api.get<Plan>(`${base}/${newest.id}`);
    const left = plan.topics.flatMap(t => t.tasks.filter(s => !s.carried && s.status !== "completed").map(s => ({ name: t.name, ...s }))).sort((a, b) => a.day.localeCompare(b.day));
    const next = left.find(s => s.status === "in_progress") ?? left[0];
    return next ? [{ key: "r", icon: Route, title: `Study ${next.name}`, note: `Session ${next.step + 1} of your roadmap, ${next.minutes} minutes`, path: at("/career-roadmap?goal=" + goal.id) }] : [];
  },
  async () => (await api.get<Project[]>("/projects")).filter(p => p.status === "active").slice(0, 1)
    .map(p => ({ key: "p" + p.id, icon: FolderGit2, title: `Continue ${p.title}`, note: p.next ? `Next milestone: ${p.next}` : "Every milestone is done or marked", path: at("/projects?project=" + p.id) })),
];

/** What waits for the candidate, from every part of the dashboard. Nothing here is made up or estimated. */
export function NextSteps() {
  const [steps, setSteps] = useState<Step[]>(), [failed, setFailed] = useState(false);
  const load = useCallback(async () => {
    const results = await Promise.allSettled(sources.map(read => read()));
    const all = results.flatMap(r => r.status === "fulfilled" ? r.value : []);
    setSteps([...all.filter(s => s.urgent), ...all.filter(s => !s.urgent)]);
    setFailed(results.some(r => r.status === "rejected"));
  }, []);
  useEffect(() => { void load(); }, [load]);
  return <Panel aria-labelledby="next" aria-busy={!steps}>
    <PanelHeader id="next" title="What to do next" />
    {!steps ? <div className="space-y-4 p-5"><Placeholder className="h-10" /><Placeholder className="h-10" /></div> : <>
      {!steps.length && !failed && <p className="px-5 pb-5 pt-1 text-sm text-soft">Nothing is waiting for you.</p>}
      <ul className="mt-1 divide-y divide-line pb-1">{steps.slice(0, 6).map(({ key, icon: Icon, title, note, path, urgent }) => <li key={key}>
        <Link to={path} className="rc-focus flex items-center gap-4 px-5 py-3.5 transition-colors hover:bg-sunken">
          <span aria-hidden className={"grid size-9 shrink-0 place-items-center rounded-lg " + (urgent ? "bg-warn-tint text-warn" : "bg-brand-tint text-brand-ink")}><Icon size={18} /></span>
          <span className="min-w-0 flex-1"><span className="block font-medium">{title}</span><span className="mt-0.5 block text-sm text-soft [overflow-wrap:anywhere]">{note}</span></span>
          <ChevronRight size={18} aria-hidden className="shrink-0 text-faint" />
        </Link></li>)}</ul>
      {failed && <p role="alert" className="border-t border-line px-5 py-3 text-sm text-soft">Some of this list could not be loaded. <button type="button" onClick={load} className="rc-focus rounded font-medium text-brand-ink hover:underline">Try again</button></p>}
    </>}
  </Panel>;
}
