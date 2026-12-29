import { useCallback, useEffect, useState } from "react";
import { Availability, ScheduleActions } from "../../components/InterviewSchedule";
import { Notice, PageHeader, Panel, PanelHeader, Placeholder, Tag, type Tone } from "../../components/system";
import { api } from "../../lib/api";
import { parseApiDate } from "../../lib/datetime";
import { RoundDetails, useRoundDetails } from "./hiring/RoundDetails";

interface ApiInterview {
  version: number;
  round_number: number;
  response: string;
  id: number;
  application_id: number;
  scheduled_at: string | null;
  interview_preferences?: { duration: number };
  status: string;
  notes: string | null;
  job_title: string | null;
  company_name: string | null;
}

const states: Record<string, [string, Tone]> = { scheduled: ["Scheduled", "info"], completed: ["Completed", "good"], cancelled: ["Cancelled", "bad"] };

/** How far away the day is, in the reader's own calendar. */
function away(at: Date) {
  const start = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.round((start(at) - start(new Date())) / 86_400_000);
  if (at.getTime() < Date.now()) return "This time has passed";
  return days === 0 ? "Today" : days === 1 ? "Tomorrow" : `In ${days} days`;
}

export default function Interviews() {
  const [interviews, setInterviews] = useState<ApiInterview[]>();
  const [error, setError] = useState("");
  const rounds = useRoundDetails();
  const { reload } = rounds;
  const refresh = useCallback(() => {
    setError("");
    void reload();
    api.get<ApiInterview[]>("/interviews").then(setInterviews)
      .catch(e => setError(e instanceof Error ? e.message : "Failed to load interviews"));
  }, [reload]);
  useEffect(refresh, [refresh]);

  const time = (i: ApiInterview) => parseApiDate(i.scheduled_at)?.getTime() ?? Infinity;
  const upcoming = (interviews ?? []).filter(i => i.status === "scheduled").sort((a, b) => time(a) - time(b));
  const past = (interviews ?? []).filter(i => i.status === "completed" || i.status === "cancelled").sort((a, b) => time(b) - time(a));
  const row = (i: ApiInterview) => {
    const at = parseApiDate(i.scheduled_at), [word, tone] = states[i.status] ?? [i.status, "neutral" as Tone], open = i.status === "scheduled";
    return <article key={i.id} className="flex gap-4 px-5 py-5 max-sm:flex-col sm:gap-5">
      <div aria-hidden className="flex h-fit w-16 shrink-0 flex-col items-center rounded-lg bg-brand-tint py-2 text-brand-ink max-sm:hidden">
        <span className="text-xs font-medium">{at ? at.toLocaleDateString(undefined, { month: "short" }) : "Date"}</span>
        <span className="text-2xl font-semibold leading-tight tabular-nums">{at ? at.getDate() : "?"}</span></div>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-start justify-between gap-2"><div className="min-w-0"><h3 className="text-[17px] font-semibold tracking-[-0.01em]">{i.job_title || "Untitled Job"}</h3>
          <p className="text-sm text-soft">{i.company_name || "Company"}</p></div><Tag tone={tone}>{word}</Tag></div>
        <p className="mt-2 text-[15px]">{at ? at.toLocaleString(undefined, { weekday: "long", day: "numeric", month: "long", hour: "numeric", minute: "2-digit" }) : "Not scheduled"}{i.interview_preferences && `, ${i.interview_preferences.duration} minutes`}
          {open && at && <span className="font-medium"> · {away(at)}</span>}</p>
        <RoundDetails round={rounds.data?.find(r => r.id === i.id)} join={open} ready={i.response === "accepted"} />
        {i.notes && <p className="mt-1 text-sm text-soft">Note: {i.notes}</p>}
        <ScheduleActions candidate meeting={i} refresh={refresh} />
      </div>
    </article>;
  };
  return <div className="max-w-5xl space-y-6 text-ink [overflow-wrap:anywhere]">
    <PageHeader title="Interviews" text="See when each interview is, answer the company, and say when you are free." />
    {error && <Notice tone="bad">{error} <button type="button" className="rc-focus rounded font-medium underline underline-offset-4" onClick={refresh}>Try again</button></Notice>}
    {!interviews && !error && <><p role="status" className="sr-only">Loading interviews...</p><Placeholder className="h-56" /></>}
    {interviews && <>
      <Panel aria-labelledby="upcoming"><PanelHeader id="upcoming" title="Upcoming" />
        {upcoming.length ? <div className="mt-2 divide-y divide-line border-t border-line">{upcoming.map(row)}</div>
          : <p className="px-5 pb-5 pt-1 text-sm text-soft">No upcoming interviews. When a company books one, you can accept it or ask for another time here.</p>}</Panel>
      <div><Availability /></div>
      <Panel aria-labelledby="past"><PanelHeader id="past" title="Past" />
        {past.length ? <div className="mt-2 divide-y divide-line border-t border-line">{past.map(row)}</div> : <p className="px-5 pb-5 pt-1 text-sm text-soft">No past interviews yet.</p>}</Panel>
    </>}
  </div>;
}
