import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { ChevronRight, CircleCheck, Clock3, Plus } from "lucide-react";
import CompanyLayout from "./CompanyLayout";
import { useAccess } from "./hiring/shared";
import { closesSoon, DAY, isOpen, ranges, since, tasks, trend, upcoming, type ApplicationData, type InterviewData, type JobData, type Range, type Task } from "./metrics";
import { stateTone as tone } from "../../components/system/styles";
import { ButtonLink, Panel, PanelHeader, Placeholder, Tag, TextLink } from "../../components/system";
import { Columns } from "../../components/system/charts";
import Landscape, { CountUp, Foot, greeting, type Camp } from "../../components/landscape";
import { api } from "../../lib/api";
import { parseApiDate } from "../../lib/datetime";
import { cn } from "@/lib/utils";

type Spread = { n: number; median: number | null; note: string | null };
type Report = { times: Record<string, Spread>; least: number; bottlenecks: { text: string }[] };
type Mine = { reviews: { status: string }[]; scorecards: { status: string }[] };
type Company = { name: string; approved: boolean };
/** `null` means that it could not be loaded, `undefined` that it is loading or not for this role. */
type Data = { jobs?: JobData[] | null; apps?: ApplicationData[] | null; interviews?: InterviewData[] | null; company?: Company | null; report?: Report | null; mine?: Mine | null };

const STAGES = ["applied", "shortlisted", "interviewed", "accepted"];
const paces = [["first_response", "First response"], ["interview", "First interview booked"], ["offer", "Offer sent"], ["hire", "Offer accepted"]];
const word = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const plural = (n: number, one: string, many = one + "s") => `${n} ${n === 1 ? one : many}`;
const day = (value: string) => parseApiDate(value)?.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) ?? "";
const time = (value: string | null) => parseApiDate(value)?.toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }) ?? "";

function Failed({ what, retry }: { what: string; retry: () => void }) {
  return <p role="alert" className="px-5 pb-5 pt-2 text-sm text-soft">{what} could not be loaded. <button type="button" onClick={retry} className="rc-focus rounded font-medium text-brand-ink hover:underline">Try again</button></p>;
}
/** One frame for every state of a panel, so nothing jumps and no failure looks like a zero. */
function Block<T>({ id, title, more, data, what, retry, height = "h-40", children }: { id: string; title: string; more?: ReactNode; data: T | null | undefined; what: string; retry: () => void; height?: string; children: (data: T) => ReactNode }) {
  return <Panel aria-labelledby={id} className="min-w-0">
    <PanelHeader id={id} title={title}>{data ? more : null}</PanelHeader>
    {data === undefined ? <div className="p-5"><Placeholder className={height} /></div> : data === null ? <Failed what={what} retry={retry} /> : children(data)}
  </Panel>;
}

function Metric({ name, value, note, path }: { name: string; value: number | null | undefined; note: string; path: string }) {
  return <Link to={path} className="rc-focus group block min-w-0 bg-surface p-4 transition-colors hover:bg-sunken sm:p-5">
    <span className="flex items-center justify-between gap-2 text-sm text-soft">{name}<ChevronRight size={14} aria-hidden className="shrink-0 text-faint opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100" /></span>
    {value === undefined ? <Placeholder className="mt-3 h-12 w-24" /> : <>
      <span className={cn("mt-3 block font-display text-[28px] font-semibold leading-none tracking-[-0.03em] tabular-nums", !value && "text-faint")}>{value == null ? "–" : <CountUp value={value} />}</span>
      <span className="mt-2 block text-sm text-faint">{value === null ? "Could not be loaded" : note}</span>
    </>}
  </Link>;
}

function Applications({ apps, now }: { apps: ApplicationData[]; now: number }) {
  const [range, setRange] = useState<Range>("weeks");
  const { points, total, before } = useMemo(() => trend(apps, range, now), [apps, range, now]);
  const change = total - before;
  return <div className="space-y-5 px-5 pb-5 pt-1">
    <div className="flex flex-wrap items-end justify-between gap-3">
      <p aria-live="polite" className="text-sm text-soft"><span className="mr-2 text-[28px] font-semibold leading-none tracking-[-0.03em] text-ink tabular-nums">{total}</span>{" "}
        {change === 0 ? "same as" : `${Math.abs(change)} ${change > 0 ? "more" : "fewer"} than`} the {ranges[range]} before</p>
      <div role="group" aria-label="Period" className="flex rounded-lg bg-sunken p-0.5">{(Object.keys(ranges) as Range[]).map(r => <button key={r} type="button" aria-pressed={r === range} onClick={() => setRange(r)}
        className={cn("rc-focus h-9 rounded-md px-3 text-xs font-medium transition-colors sm:h-7 sm:px-2.5", r === range ? "bg-surface text-ink shadow-panel" : "text-soft hover:text-ink")}>{ranges[r]}</button>)}</div>
    </div>
    {total ? <Columns points={points} every={range === "days" ? 7 : range === "weeks" ? 3 : 2} caption={`Applications in the last ${ranges[range]}`} unit={n => plural(n, "application")} />
      : <p className="grid h-52 place-items-center rounded-lg bg-sunken px-4 text-center text-sm text-soft">No applications arrived in the last {ranges[range]}.</p>}
  </div>;
}

function Attention({ list }: { list: Task[] }) {
  if (!list.length) return <p className="flex items-center gap-2.5 px-5 pb-5 pt-2 text-sm text-soft"><CircleCheck size={18} aria-hidden className="text-good" />Nothing is waiting for you.</p>;
  return <ul className="mt-1 divide-y divide-line pb-1">{list.map(t => <li key={t.text}>
    <Link to={t.path} className="rc-focus group flex items-start gap-3 px-5 py-3 text-sm transition-colors hover:bg-sunken">
      <Clock3 size={16} strokeWidth={1.75} aria-hidden className="mt-0.5 shrink-0 text-warn" />
      <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">{t.text}</span><span className="shrink-0 font-medium text-brand-ink group-hover:underline">{t.action}</span>
    </Link></li>)}</ul>;
}

function Recent({ apps }: { apps: ApplicationData[] }) {
  if (!apps.length) return <p className="px-5 pb-6 pt-2 text-sm text-soft">No applications yet. They appear here as soon as candidates apply.</p>;
  return <ul className="mt-1 divide-y divide-line pb-1">{apps.slice(0, 6).map(a => <li key={a.id}>
    <Link to={`/company/applicants/${a.id}`} className="rc-focus flex items-center gap-4 px-5 py-3 transition-colors hover:bg-sunken">
      <span className="min-w-0 flex-1"><span className="block truncate text-sm font-medium">{a.applicant_name || "Candidate"}</span><span className="mt-0.5 block truncate text-sm text-soft">{a.job_title || "Application"}</span></span>
      <span className="hidden w-24 text-right text-sm text-soft tabular-nums xl:block">{a.match_score == null ? <span className="text-faint">Not scored</span> : `${a.match_score}% match`}</span>
      <span className="hidden w-24 text-right text-sm text-faint tabular-nums sm:block">{day(a.created_at)}</span>
      <span className="flex justify-end sm:w-24"><Tag tone={tone[a.status]}>{word(a.status)}</Tag></span>
    </Link></li>)}</ul>;
}

/** Applicants on the trail, one light each. Closed applications are named beside it. */
function trail(apps: ApplicationData[]) {
  const at = (status: string) => apps.filter(a => a.status === status);
  const camps: Camp[] = STAGES.map(s => ({ name: word(s), count: at(s).length, path: "/company/applicants",
    lights: at(s).map(a => ({ id: a.id, title: a.applicant_name || "Candidate", note: `${a.job_title || "Application"}, ${day(a.created_at)}`, path: `/company/applicants/${a.id}` })) }));
  return { camps, closed: ["rejected", "withdrawn"].filter(s => at(s).length).map(s => `${at(s).length} ${s}`).join(", ") };
}

function Meetings({ list }: { list: InterviewData[] }) {
  if (!list.length) return <p className="px-5 pb-5 pt-2 text-sm text-soft">No interview is planned.</p>;
  return <ul className="mt-1 divide-y divide-line pb-1">{list.slice(0, 4).map(i => <li key={i.id}>
    <Link to="/company/interview" className="rc-focus block px-5 py-3 text-sm transition-colors hover:bg-sunken">
      <span className="flex items-center justify-between gap-3"><span className="truncate font-medium">{i.applicant_name || "Candidate"}</span>{i.response === "accepted" ? <Tag tone="good">Confirmed</Tag> : i.response === "pending" ? <Tag>Not confirmed</Tag> : i.response ? <Tag tone="warn">{word(i.response)}</Tag> : null}</span>
      <span className="mt-0.5 block truncate text-soft">{i.job_title || "Interview"}{i.round_number ? `, round ${i.round_number}` : ""}</span><span className="mt-0.5 block text-faint tabular-nums">{time(i.scheduled_at)}</span>
    </Link></li>)}</ul>;
}

function OpenJobs({ jobs, now }: { jobs: JobData[]; now: number }) {
  const open = jobs.filter(isOpen).sort((a, b) => (b.applicant_count ?? 0) - (a.applicant_count ?? 0));
  if (!open.length) return <p className="px-5 pb-6 pt-2 text-sm text-soft">{jobs.length ? "All job postings are closed." : "No job postings yet. Post your first job to receive applications."}</p>;
  const top = Math.max(1, ...open.map(j => j.applicant_count ?? 0));
  return <ul className="mt-1 divide-y divide-line pb-1">{open.slice(0, 5).map(j => <li key={j.id}>
    <Link to={`/company/job-postings/${j.id}`} className="rc-focus flex items-center gap-4 px-5 py-3 text-sm transition-colors hover:bg-sunken">
      <span className="min-w-0 flex-1"><span className="block truncate font-medium">{j.title}</span>
        <span className="mt-0.5 block truncate text-soft">{closesSoon(j, now) ? `Closes ${time(j.closes_at ?? null)}` : j.location || "Location not stated"}</span></span>
      <span aria-hidden className="hidden h-2 w-28 rounded-full bg-sunken sm:block"><span className="block h-full rounded-full bg-brand" style={{ width: `${100 * (j.applicant_count ?? 0) / top}%` }} /></span>
      <span className="w-24 text-right text-soft tabular-nums">{plural(j.applicant_count ?? 0, "applicant")}</span>
    </Link></li>)}</ul>;
}

function Pace({ report }: { report: Report }) {
  if (paces.every(([key]) => report.times[key]?.median == null)) return <p className="px-5 pb-5 pt-1 text-sm text-soft">Not enough applications yet to show typical times. A step needs at least {report.least} cases.</p>;
  return <div className="px-5 pb-5 pt-1"><p className="text-sm text-faint">Median days from application, last 180 days</p>
    <dl className="mt-3 space-y-2.5 text-sm">{paces.map(([key, name]) => {
      const s = report.times[key];
      return <div key={key} className="flex items-baseline justify-between gap-3"><dt className="text-soft">{name}</dt><dd className={s?.median == null ? "text-faint" : "font-medium tabular-nums"}>{s?.median == null ? s?.note ?? "No cases yet" : plural(s.median, "day")}</dd></div>;
    })}</dl></div>;
}

export default function Dashboard() {
  const { access, can, status, loading } = useAccess();
  const [data, setData] = useState<Data>({});
  const [now, setNow] = useState(Date.now);
  const tools = !!access, sees = { jobs: can("view"), apps: can("applications"), interviews: can("interviews"), report: tools && can("analytics"), mine: tools && can("evaluate") };
  const key = loading ? "" : JSON.stringify(sees);

  // Each part arrives on its own. One slow or failed answer does not hold back the others.
  const load = useCallback(async () => {
    if (!key) return;
    const may = JSON.parse(key) as typeof sees;
    const get = async <K extends keyof Data>(name: K, path: string) => {
      const value = await api.get<NonNullable<Data[K]>>(path).catch(() => null);
      setData(d => ({ ...d, [name]: value }));
      return value;
    };
    // Reviews and analytics open once an admin approves the company, so they wait for that answer.
    const about = get("company", "/companies/me");
    const approved = async <K extends keyof Data>(name: K, path: string) => (await about)?.approved === false ? undefined : get(name, path);
    setNow(Date.now());
    await Promise.all([about, may.jobs && get("jobs", "/jobs"), may.apps && get("apps", "/applications"), may.interviews && get("interviews", "/interviews"), may.report && approved("report", "/hiring/analytics"), may.mine && approved("mine", "/hiring/mine")]);
  }, [key]);
  useEffect(() => { void load(); }, [load]);

  const { jobs, apps, interviews, company, report, mine } = data;
  const next = useMemo(() => interviews && upcoming(interviews, now), [interviews, now]);
  const advanced = apps?.filter(a => a.status === "accepted" || a.status === "interviewed").length;
  const list = useMemo(() => {
    const own = (mine?.reviews.filter(r => r.status === "assigned").length ?? 0) + (mine?.scorecards.filter(s => s.status === "draft").length ?? 0);
    return [...(own ? [{ text: `${plural(own, "review or scorecard", "reviews and scorecards")} ${own === 1 ? "waits" : "wait"} for you`, path: "/company/my-reviews", action: "Open" }] : []),
      ...tasks({ jobs, apps, interviews, now }), ...(report?.bottlenecks ?? []).map(b => ({ text: b.text, path: "/company/analytics", action: "Analyze" }))];
  }, [jobs, apps, interviews, mine, report, now]);
  const closed = company?.approved === false;
  const waiting = loading || sees.jobs && jobs === undefined || sees.apps && apps === undefined || sees.interviews && interviews === undefined || sees.mine && !closed && mine === undefined;
  const missing = [jobs === null && "jobs", apps === null && "applications", interviews === null && "interviews", mine === null && "reviews"].filter(Boolean);
  const metrics = [
    sees.jobs && { name: "Active job postings", value: jobs && jobs.filter(isOpen).length, path: "/company/job-postings", note: jobs ? (n => n ? `${n} ${n === 1 ? "closes" : "close"} within 7 days` : `${jobs.length} in total`)(jobs.filter(j => closesSoon(j, now)).length) : "" },
    sees.apps && { name: "Total applicants", value: apps && apps.length, path: "/company/applicants", note: apps ? `${since(apps, now - 30 * DAY)} in the last 30 days` : "" },
    sees.interviews && { name: "Interviews scheduled", value: next && next.length, path: "/company/interview", note: interviews ? `${interviews.filter(i => i.status === "completed").length} completed` : "" },
    sees.apps && { name: "Candidates advanced", value: apps && advanced, path: "/company/applicants", note: apps ? `Interviewed or accepted, ${apps.filter(a => a.status === "accepted").length} accepted` : "" },
  ].filter(m => !!m);
  const name = access?.company.name ?? company?.name;
  const retry = () => void load();
  const process = sees.jobs || sees.apps || sees.report;   // Interviewers only have their own reviews.

  const way = apps && trail(apps);

  return <CompanyLayout><div aria-busy={waiting}>
    <Landscape what={sees.apps ? "Your applicants" : "Welcome"} limit={1280} title={greeting() + (name ? `, ${name}` : "")} camps={way?.camps} closed={way?.closed} busy={waiting}
      text={!process ? "Your open reviews and scorecards." : apps?.length ? "Every light is an applicant on the way to an offer." : "Your jobs, applicants and interviews at a glance."}
      actions={<>
        {can("jobs") && <ButtonLink tone="primary" to="/company/job-postings"><Plus size={16} aria-hidden />Post New Job</ButtonLink>}
        {sees.interviews && <ButtonLink to="/company/interview">Schedule Interview</ButtonLink>}
        {sees.apps && <ButtonLink to="/company/applicants" className="hidden sm:inline-flex">View Applicants</ButtonLink>}
      </>} />
    {waiting && <p role="status" className="sr-only">Loading dashboard...</p>}

    <Foot wide>
    {company?.approved === false && <p role="status" className="flex items-start gap-3 rounded-xl border border-warn/30 bg-warn-tint p-4 text-sm text-warn"><Clock3 size={18} aria-hidden className="shrink-0" />Your company is pending approval. You will be able to post jobs and schedule interviews once an admin approves your profile.</p>}
    {status === 404 && <Panel className="flex flex-wrap items-center justify-between gap-4 p-5"><p className="text-sm text-soft">This account has no company profile yet. Set it up to start hiring.</p><ButtonLink to="/company/profile">Set up company profile</ButtonLink></Panel>}

    {!!metrics.length && <Panel aria-label="Hiring overview" className={cn("grid gap-px overflow-hidden bg-line", metrics.length > 1 && "grid-cols-2", metrics.length > 2 && "lg:grid-cols-4")}>
      {metrics.map(m => <Metric key={m.name} {...m} />)}
    </Panel>}

    <div className={cn("grid grid-cols-[minmax(0,1fr)] items-start gap-6", process && "lg:grid-cols-[minmax(0,1fr)_340px]")}>
      {process && <div className="space-y-6">
        {sees.apps && <Block id="trend" title="Applications received" data={apps} what="Applications" retry={retry} height="h-64">{a => <Applications apps={a} now={now} />}</Block>}
        {sees.apps && <Block id="recent" title="Recent applications" data={apps} what="Applications" retry={retry} height="h-72" more={!!apps?.length && <TextLink to="/company/applicants">View all</TextLink>}>{a => <Recent apps={a} />}</Block>}
        {sees.jobs && <Block id="jobs" title="Open jobs" data={jobs} what="Jobs" retry={retry} more={!!jobs?.length && <TextLink to="/company/job-postings">View all</TextLink>}>{j => <OpenJobs jobs={j} now={now} />}</Block>}
      </div>}
      <div className="space-y-6 max-lg:order-first">
        <Panel aria-labelledby="attention" className="min-w-0"><PanelHeader id="attention" title="Needs attention" />
          {waiting ? <div className="p-5"><Placeholder className="h-24" /></div> : <>
            {(!missing.length || !!list.length) && <Attention list={list} />}
            {!!missing.length && <Failed what={word(missing.join(" and "))} retry={retry} />}
          </>}
        </Panel>
        {sees.interviews && <Block id="meetings" title="Upcoming interviews" data={next} what="Interviews" retry={retry} more={!!next?.length && <TextLink to="/company/interview">View all</TextLink>}>{l => <Meetings list={l} />}</Block>}
        {sees.report && !closed && <Block id="pace" title="Hiring pace" data={report} what="Hiring pace" retry={retry} more={<TextLink to="/company/analytics">Analytics</TextLink>}>{r => <Pace report={r} />}</Block>}
      </div>
    </div>
    </Foot>
  </div></CompanyLayout>;
}
