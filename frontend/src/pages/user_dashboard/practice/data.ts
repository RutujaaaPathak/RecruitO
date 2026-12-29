import { parseApiDate } from "../../../lib/datetime";

/** The result a link asks for, for example "?result=12". */
export const wantedResult = (): number => Number(new URLSearchParams(window.location.search).get("result")) || 0;

export type Key = "aptitude" | "technical" | "job" | "coding" | "hr" | "interview";

/** One attempt of any kind. `score` is out of 100 for tests and out of 10 for interviews. */
export interface Attempt { key: Key; id: number; about: string; done: boolean; score: number | null; of: 100 | 10; at: Date | null; ends: Date | null; answered: string; link: string }

export const PAGE: Record<Key, string> = {
  aptitude: "/dashboard/aptitude-test", technical: "/dashboard/technical-mcq-test", job: "/dashboard/mcq-assessment",
  coding: "/dashboard/coding-test", hr: "/dashboard/video-interview?type=hr", interview: "/dashboard/video-interview",
};
export const NAME: Record<Key, string> = {
  aptitude: "Aptitude test", technical: "Technical MCQ", job: "Questions for a job", coding: "Coding test", hr: "HR interview", interview: "Technical interview",
};

interface Test { id: number; practice_type?: string; section?: string; difficulty?: string; job_title: string | null; company_name: string | null; status: string; total_questions: number; answered_count: number; time_limit_minutes: number; percentage: number | null; started_at: string; completed_at: string | null }
interface Coding { id: number; job_title: string | null; company_name: string | null; status: string; total_problems: number; solved_count: number; score: number | null; started_at: string; completed_at: string | null }
interface Interview { id: number; focus?: { labels?: string[] } | null; interview_type: string; job_title: string | null; status: string; overall_score: number | null; started_at: string; ended_at?: string | null; completed_at?: string | null }

const words = (s: string) => s.replace(/_/g, " ").replace(/^./, c => c.toUpperCase());
const job = (t: { job_title: string | null; company_name?: string | null }) => [t.job_title, t.company_name].filter(Boolean).join(" at ");
const result = (key: Key, id: number) => PAGE[key] + (PAGE[key].includes("?") ? "&" : "?") + "result=" + id;

export const fromTest = (t: Test, key: Key): Attempt => {
  const start = parseApiDate(t.started_at), done = t.status === "completed";
  const topic = [t.section && t.section !== "mixed" ? words(t.section) : "", t.difficulty && t.difficulty !== "mixed" ? t.difficulty : ""].filter(Boolean).join(", ");
  return { key, id: t.id, about: key === "job" ? job(t) : topic || "Mixed topics", done, score: done ? t.percentage : null, of: 100, at: parseApiDate(t.completed_at) ?? start,
    ends: !done && start ? new Date(start.getTime() + t.time_limit_minutes * 60000) : null, answered: `${t.answered_count} of ${t.total_questions} answered`, link: done ? result(key, t.id) : PAGE[key] };
};
export const fromCoding = (t: Coding): Attempt => {
  const done = t.status === "completed";
  return { key: "coding", id: t.id, about: job(t), done, score: done ? t.score : null, of: 100, at: parseApiDate(t.completed_at ?? t.started_at), ends: null, answered: `${t.solved_count} of ${t.total_problems} solved`, link: done ? result("coding", t.id) : PAGE.coding };
};
export const fromInterview = (t: Interview, spoken = false): Attempt => {
  const key = t.interview_type === "hr" ? "hr" : "interview", done = t.status === "completed", labels = [...new Set(t.focus?.labels ?? [])];
  return { key, id: t.id, about: labels.slice(0, 3).join(", ") + (labels.length > 3 ? ` and ${labels.length - 3} more` : "") || t.job_title || "Practice interview", done, score: done ? t.overall_score : null, of: 10,
    at: parseApiDate(t.ended_at ?? t.completed_at ?? t.started_at), ends: null, answered: "", link: done ? result(key, t.id) + (spoken ? "&kind=audio" : "") : PAGE[key] };
};

export interface Meeting { status: string; at: string | null; response: string; kind: string | null; label: string; company: string; job: { title: string } }
export interface Step { title: string; text: string; action: string; link: string }

const ORDER: Key[] = ["aptitude", "technical", "interview", "hr", "coding", "job"];
const day = (d: Date) => d.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });

/** What to practise next, with the reason. Every reason comes from the candidate's own records. */
export function nextStep(all: Attempt[], meetings: Meeting[], applied: boolean, now: Date): Step {
  // A practice interview or a coding test has no end that the list knows, so it can always be continued.
  const open = all.find(a => !a.done && (!a.ends || a.ends > now));
  if (open) {
    const left = open.ends ? Math.max(1, Math.ceil((open.ends.getTime() - now.getTime()) / 60000)) : null;
    return { title: `Finish your ${lower(open.key)}`, text: [open.about, open.answered, left ? `${left} min left` : ""].filter(Boolean).join(" · "), action: "Continue", link: open.link };
  }
  const meeting = meetings.map(m => ({ ...m, when: parseApiDate(m.at) })).filter(m => m.status === "scheduled" && m.response !== "declined" && m.when && m.when > now).sort((a, b) => a.when!.getTime() - b.when!.getTime())[0];
  if (meeting) {
    const key: Key = /\bhr|screen|culture|behav/i.test(`${meeting.kind} ${meeting.label}`) ? "hr" : "interview";
    return { title: `Practise a ${key === "hr" ? "HR" : "technical"} interview`.replace("a HR", "an HR"), text: `Your interview for ${meeting.job.title} at ${meeting.company} is on ${day(meeting.when!)}.`, action: "Start", link: PAGE[key] };
  }
  const possible = ORDER.filter(k => applied || (k !== "coding" && k !== "job"));
  const fresh = possible.find(k => !all.some(a => a.key === k));
  if (!all.some(a => a.done)) return { title: "Start with an aptitude test", text: "It is short, and it shows which topics need practice.", action: "Start", link: PAGE.aptitude };
  if (fresh) return { title: `Try your first ${lower(fresh)}`, text: "You have not practised this yet.", action: "Start", link: PAGE[fresh] };
  const last = possible.map(k => all.find(a => a.key === k && a.done && a.score !== null)).filter((a): a is Attempt => !!a);
  const weak = last.sort((a, b) => a.score! / a.of - b.score! / b.of)[0];
  return weak ? { title: `Repeat the ${lower(weak.key)}`, text: `Your last result was ${scoreText(weak)}, your lowest at the moment.`, action: "Start", link: PAGE[weak.key] }
    : { title: "Take an aptitude test", text: "A short test keeps you in practice.", action: "Start", link: PAGE.aptitude };
}

export const lower = (key: Key) => key === "hr" ? NAME.hr : key === "technical" ? "technical MCQ" : NAME[key].toLowerCase();
export const scoreText = (a: Attempt) => a.of === 100 ? `${a.score}%` : `${a.score} out of 10`;
