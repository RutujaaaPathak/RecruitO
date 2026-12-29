import type { Point } from "../../components/system/charts";
import { parseApiDate } from "../../lib/datetime";

/* The numbers of the dashboard, counted from the company's own records. Nothing here is estimated. */
export type JobData = { id: number; title: string; status: string; location?: string | null; posted_on?: string; closes_at?: string | null; applicant_count?: number };
export type ApplicationData = { id: number; status: string; job_title: string | null; created_at: string; match_score?: number | null; applicant_name?: string | null };
export type InterviewData = { id: number; status: string; job_title: string | null; scheduled_at: string | null; applicant_name?: string | null; round_number?: number; response?: string };

export const DAY = 86_400_000;
const at = (value: string | null | undefined) => parseApiDate(value)?.getTime() ?? NaN;
const short = (d: Date) => d.toLocaleDateString(undefined, { day: "numeric", month: "short" });

export const isOpen = (job: JobData) => job.status.toLowerCase() === "open";
export const closesSoon = (job: JobData, now: number) => { const t = at(job.closes_at); return isOpen(job) && t > now && t < now + 7 * DAY; };
export const since = (apps: ApplicationData[], from: number, until = Infinity) => apps.filter(a => { const t = at(a.created_at); return t >= from && t < until; }).length;
export const upcoming = (interviews: InterviewData[], now: number) => interviews.filter(i => i.status === "scheduled" && at(i.scheduled_at) >= now).sort((a, b) => at(a.scheduled_at) - at(b.scheduled_at));

export const ranges = { days: "30 days", weeks: "12 weeks", months: "12 months" } as const;
export type Range = keyof typeof ranges;

/** Applications per day, per seven days up to today, or per calendar month, and the period before for comparison. */
export function trend(apps: ApplicationData[], range: Range, now: number): { points: Point[]; total: number; before: number } {
  const today = new Date(now);
  const day = (back: number) => new Date(today.getFullYear(), today.getMonth(), today.getDate() - back);
  const month = (back: number) => new Date(today.getFullYear(), today.getMonth() - back, 1);
  const starts = range === "days" ? Array.from({ length: 30 }, (_, i) => day(29 - i))
    : range === "weeks" ? Array.from({ length: 12 }, (_, i) => day(83 - 7 * i))
    : Array.from({ length: 12 }, (_, i) => month(11 - i));
  const end = day(-1);
  const points = starts.map((start, i) => {
    const next = starts[i + 1] ?? end, last = new Date(next.getTime() - DAY / 2);
    const value = since(apps, start.getTime(), next.getTime());
    if (range === "months") return { value, label: start.toLocaleDateString(undefined, { month: "short" }), full: start.toLocaleDateString(undefined, { month: "long", year: "numeric" }) };
    return { value, label: short(start), full: range === "days" ? short(start) : `${short(start)} to ${short(last)}` };
  });
  const previous = range === "days" ? day(59) : range === "weeks" ? day(167) : month(23);
  return { points, total: points.reduce((sum, p) => sum + p.value, 0), before: since(apps, previous.getTime(), starts[0].getTime()) };
}

export type Task = { text: string; path: string; action: string };
const count = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

/** Things a person can act on now, most urgent first. */
export function tasks({ jobs, apps, interviews, now }: { jobs?: JobData[] | null; apps?: ApplicationData[] | null; interviews?: InterviewData[] | null; now: number }): Task[] {
  const out: Task[] = [], add = (n: number, one: string, many: string, path: string, action: string) => { if (n) out.push({ text: count(n, one, many), path, action }); };
  const live = (interviews ?? []).filter(i => i.status === "scheduled");
  add(live.filter(i => i.response === "reschedule requested").length, "candidate asks for another interview time", "candidates ask for another interview time", "/company/interview", "Reschedule");
  add(live.filter(i => at(i.scheduled_at) < now - DAY / 12).length, "interview has passed and is still marked as scheduled", "interviews have passed and are still marked as scheduled", "/company/interview", "Update");
  add((apps ?? []).filter(a => a.status === "applied" && at(a.created_at) < now - 7 * DAY).length, "application is still at “Applied” after 7 days", "applications are still at “Applied” after 7 days", "/company/applicants", "Review");
  add((jobs ?? []).filter(j => closesSoon(j, now)).length, "open job closes within 7 days", "open jobs close within 7 days", "/company/job-postings", "Check");
  add((jobs ?? []).filter(j => isOpen(j) && !j.applicant_count && at(j.posted_on) < now - 7 * DAY).length, "open job has no applicants after 7 days", "open jobs have no applicants after 7 days", "/company/job-postings", "Improve");
  return out;
}
