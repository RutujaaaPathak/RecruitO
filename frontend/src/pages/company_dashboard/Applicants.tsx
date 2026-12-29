import { useCallback, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ChevronRight, Search } from "lucide-react";
import CompanyLayout from "./CompanyLayout";
import { api } from "../../lib/api";
import { parseApiDate } from "../../lib/datetime";
import { EmptyState, Initials, Notice, PageHeader, Panel, Placeholder, Tag } from "../../components/system";
import { button, control, stateTone } from "../../components/system/styles";
import { cn } from "@/lib/utils";
import { ApiApplication, toUIApplicant } from "./applicantsData";

const statuses = ["applied", "shortlisted", "interviewed", "accepted", "rejected", "withdrawn"];
const word = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const time = (a: ApiApplication) => parseApiDate(a.created_at)?.getTime() ?? 0;
const orders: Record<string, [string, (a: ApiApplication, b: ApiApplication) => number]> = {
  newest: ["Newest first", (a, b) => time(b) - time(a)],
  oldest: ["Oldest first", (a, b) => time(a) - time(b)],
  match: ["Best resume match", (a, b) => (b.match_score ?? -1) - (a.match_score ?? -1)],
};

export default function Applicants() {
  const [apps, setApps] = useState<ApiApplication[]>();
  const [error, setError] = useState("");
  const [params, setParams] = useSearchParams();
  const load = useCallback(() => {
    setError("");
    api.get<ApiApplication[]>("/applications").then(setApps).catch((e) => setError(e instanceof Error ? e.message : "Failed to load applicants"));
  }, []);
  useEffect(load, [load]);

  // The filters live in the address, so the list looks the same after opening an applicant and coming back.
  const value = (key: string) => params.get(key) ?? "";
  const set = (key: string, to: string) => setParams((old) => { const p = new URLSearchParams(old); if (to) p.set(key, to); else p.delete(key); return p; }, { replace: true });
  const text = value("text").trim().toLowerCase(), job = value("job"), status = value("status"), order = value("order") in orders ? value("order") : "newest";
  const jobs = [...new Map((apps ?? []).map((a) => [a.job_id, a.job_title ?? "Unknown role"]))].sort((a, b) => a[1].localeCompare(b[1]));
  const fitting = (apps ?? []).filter((a) => (!job || String(a.job_id) === job) && (!text || `${a.applicant_name ?? ""} ${(a.applicant_skills ?? []).join(" ")}`.toLowerCase().includes(text)));
  const shown = fitting.filter((a) => !status || a.status === status).sort(orders[order][1]);
  const count = (s: string) => fitting.filter((a) => a.status === s).length;

  return (
    <CompanyLayout>
      <div className="mx-auto max-w-7xl space-y-6">
        <PageHeader title="Applicants" text="Everyone who applied to your jobs." />
        {error && <Notice tone="bad">{error} <button type="button" className="rc-focus rounded font-medium underline underline-offset-4" onClick={load}>Try again</button></Notice>}
        {!apps && !error && <div role="status"><span className="sr-only">Loading applicants...</span><Placeholder className="h-72" /></div>}
        {apps?.length === 0 && <EmptyState title="No applications received yet.">They appear here as soon as candidates apply to your open jobs.</EmptyState>}

        {!!apps?.length && <>
          <div className="space-y-4">
            <div role="search" className="flex flex-wrap gap-3">
              <label className="relative min-w-0 grow basis-full sm:basis-64"><span className="sr-only">Search by name or skill</span><Search size={16} aria-hidden className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-faint" />
                <input type="search" className={cn(control, "w-full pl-9")} placeholder="Search by name or skill" value={value("text")} onChange={(e) => set("text", e.target.value)} /></label>
              <select aria-label="Job" className={cn(control, "max-sm:flex-1")} value={job} onChange={(e) => set("job", e.target.value)}><option value="">All jobs</option>{jobs.map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select>
              <select aria-label="Order" className={cn(control, "max-sm:flex-1")} value={order} onChange={(e) => set("order", e.target.value)}>{Object.entries(orders).map(([key, [name]]) => <option key={key} value={key}>{name}</option>)}</select>
            </div>
            <div role="group" aria-label="Status" className="flex flex-wrap gap-2">{["", ...statuses.filter((s) => s === status || apps.some((a) => a.status === s))].map((s) => <button key={s} type="button" aria-pressed={s === status} onClick={() => set("status", s)}
              className={cn("rc-focus min-h-9 rounded-lg border px-3 text-sm font-medium transition-colors", s === status ? "border-brand bg-brand-tint text-brand-ink" : "border-line-strong bg-surface text-soft hover:text-ink")}>{s ? word(s) : "All"} <span className="tabular-nums">{s ? count(s) : fitting.length}</span></button>)}</div>
          </div>

          {shown.length ? <Panel>
            <ul className="divide-y divide-line">{shown.map((app) => {
              const a = toUIApplicant(app), skills = app.applicant_skills ?? [];
              return <li key={app.id}><Link to={`/company/applicants/${app.id}`} state={{ list: params.size ? `?${params}` : "" }} aria-label={`View ${a.name}, ${a.role}`} className="rc-focus flex items-center gap-4 px-5 py-4 transition-colors hover:bg-sunken/60">
                <Initials name={a.name} className="size-10 max-sm:hidden" />
                <span className="min-w-0 flex-1 [overflow-wrap:anywhere]"><span className="block font-medium">{a.name}</span><span className="mt-0.5 block text-sm text-soft">{a.role}</span>
                  {skills.length > 0 && <span className="mt-0.5 block truncate text-sm text-faint">{skills.slice(0, 6).join(", ")}{skills.length > 6 && ` and ${skills.length - 6} more`}</span>}
                  <span className="mt-1 block text-sm text-soft lg:hidden">{a.match === null ? "Not scored" : `${a.match}% resume match`}</span></span>
                <span className="hidden w-36 text-right text-sm tabular-nums lg:block">{a.match === null ? <span className="text-faint">Not scored</span> : <><b className="font-semibold">{a.match}%</b> <span className="text-soft">resume match</span></>}</span>
                <span className="hidden w-28 text-right text-sm text-soft tabular-nums sm:block">{parseApiDate(app.created_at)?.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}</span>
                <span className="flex justify-end sm:w-24"><Tag tone={stateTone[a.status]}>{word(a.status)}</Tag></span>
                <ChevronRight size={16} aria-hidden className="shrink-0 text-faint" />
              </Link></li>;
            })}</ul>
          </Panel> : <EmptyState title="No applicant fits these filters."><button type="button" className={button.text} onClick={() => setParams({}, { replace: true })}>Clear filters</button></EmptyState>}
          <p className="text-sm text-faint">Resume match says how closely a resume fits the job text. It does not predict a hiring result.</p>
        </>}
      </div>
    </CompanyLayout>
  );
}
