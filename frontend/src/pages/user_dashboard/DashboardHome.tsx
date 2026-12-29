import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Check, FileUp, Search } from "lucide-react";
import Landscape, { Foot, greeting, type Camp } from "../../components/landscape";
import { ButtonLink, Panel, PanelHeader, Placeholder, Tag, TextLink, type Tone } from "../../components/system";
import { api } from "../../lib/api";
import { parseApiDate } from "../../lib/datetime";
import { cn } from "@/lib/utils";
import { NextSteps } from "./home/NextSteps";

interface ProfileData {
  name: string;
  phone: string | null;
  category: string | null;
  skills: string[] | null;
}

interface ApplicationData {
  id: number;
  job_title: string | null;
  company_name: string | null;
  status: string;
  created_at: string;
}

const tone: Record<string, Tone> = { applied: "neutral", shortlisted: "brand", interviewed: "info", accepted: "good", rejected: "bad", withdrawn: "neutral" };
const STAGES = ["applied", "shortlisted", "interviewed", "accepted"];
const word = (status: string) => status.charAt(0).toUpperCase() + status.slice(1);
const day = (value: string) => parseApiDate(value)?.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) ?? "";

const parts = (p: ProfileData) => [
  { name: "Name", done: !!p.name, tip: "Add your name." },
  { name: "Phone number", done: !!p.phone, tip: "Add your phone number to complete your profile." },
  { name: "Career category", done: !!p.category, tip: "Select a career category to get better job matches." },
  { name: "Skills", done: !!p.skills?.length, tip: "Add your skills to improve job matching." },
];

function Failed({ what, retry }: { what: string; retry: () => void }) {
  return <p role="alert" className="px-5 pb-5 pt-2 text-sm text-soft">{what} could not be loaded. <button type="button" onClick={retry} className="rc-focus rounded font-medium text-brand-ink hover:underline">Try again</button></p>;
}

/** Applications on the trail. Closed ones are named beside it, not hidden. */
function trail(applications: ApplicationData[]) {
  const at = (status: string) => applications.filter(a => a.status === status);
  const camps: Camp[] = STAGES.map(status => ({ name: word(status), count: at(status).length, path: "/dashboard/applications",
    lights: at(status).map(a => ({ id: a.id, title: a.job_title || "Unknown Role", note: `${a.company_name || "Unknown Company"}, ${day(a.created_at)}`, path: "/dashboard/applications" })) }));
  const closed = ["rejected", "withdrawn"].filter(s => at(s).length).map(s => `${at(s).length} ${s}`).join(", ");
  return { camps, closed };
}

/** The O of RecruitO, filled as far as the profile is. */
function Ring({ value }: { value: number }) {
  return <div role="meter" aria-label="Profile strength" aria-valuemin={0} aria-valuemax={100} aria-valuenow={value} className="relative mx-auto size-36">
    <svg aria-hidden viewBox="0 0 120 120" className="size-full -rotate-90">
      <circle cx="60" cy="60" r="50" fill="none" strokeWidth="12" className="stroke-sunken" />
      {value > 0 && <circle cx="60" cy="60" r="50" fill="none" strokeWidth="12" strokeLinecap="round" pathLength={1} strokeDasharray={`${value / 100} 1`} className="rc-ring stroke-sun" />}
    </svg>
    <span className="absolute inset-0 grid place-items-center font-display text-[32px] font-semibold tracking-[-0.03em] tabular-nums">{value}%</span>
  </div>;
}

export default function DashboardHome() {
  // `null` means that it could not be loaded. An empty list means that there is nothing yet.
  const [profile, setProfile] = useState<ProfileData | null>();
  const [applications, setApplications] = useState<ApplicationData[] | null>();

  const load = useCallback(async () => {
    const [person, sent] = await Promise.all([
      api.get<ProfileData>("/profile").catch(() => null),
      api.get<ApplicationData[]>("/applications").catch(() => null),
    ]);
    setProfile(person);
    setApplications(sent);
  }, []);
  useEffect(() => { void load(); }, [load]);

  const loading = profile === undefined || applications === undefined;
  const checks = profile ? parts(profile) : [];
  const strength = checks.filter(c => c.done).length * 25;
  const next = checks.find(c => !c.done)?.tip
    ?? (applications?.length === 0 ? "Start applying to jobs to track your progress here." : "Your profile is looking good. Keep applying to more jobs.");

  const way = applications && trail(applications);
  const name = profile?.name ? `, ${profile.name.trim().split(/\s+/)[0]}` : "";
  const open = way?.camps.reduce((sum, c) => sum + c.count, 0);

  return <div aria-busy={loading}>
    <Landscape what="Your applications" title={greeting() + name} camps={way?.camps} closed={way?.closed} busy={loading}
      text={open ? `${open} ${open === 1 ? "application is" : "applications are"} on the trail. Every light is one of them.` : applications?.length ? "No application is open right now. The next one starts a new trail." : applications ? "Your trail starts with the first application." : "Track your job applications, interviews and profile growth."}
      actions={<><ButtonLink tone="primary" to="/dashboard/jobs"><Search size={16} aria-hidden />Browse Jobs</ButtonLink>
        <ButtonLink to="/dashboard/resume"><FileUp size={16} aria-hidden />Upload Resume</ButtonLink></>} />
    {loading && <p role="status" className="sr-only">Loading dashboard...</p>}

    <Foot>
    <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
      <div className="space-y-6">
      <NextSteps />
      <Panel aria-labelledby="recent">
        <PanelHeader id="recent" title="Recent applications">{!!applications?.length && <TextLink to="/dashboard/applications">View all</TextLink>}</PanelHeader>
        {loading ? <div className="space-y-4 p-5">{[0, 1, 2, 3].map(i => <Placeholder key={i} className="h-10" />)}</div>
          : !applications ? <Failed what="Your applications" retry={load} />
          : !applications.length ? <div className="px-5 pb-6 pt-2">
              <p className="text-sm text-soft">No applications yet. Browse jobs to get started.</p>
              <ButtonLink tone="primary" to="/dashboard/jobs" className="mt-4">Find a job</ButtonLink>
            </div>
          : <ul className="mt-1 divide-y divide-line pb-1">{applications.slice(0, 5).map(app => <li key={app.id}>
              <Link to="/dashboard/applications" className="rc-focus flex items-center gap-4 px-5 py-3.5 transition-colors hover:bg-sunken">
                <span className="min-w-0 flex-1">
                  <span className="block font-medium [overflow-wrap:anywhere] sm:truncate">{app.job_title || "Unknown Role"}</span>
                  <span className="mt-0.5 block truncate text-sm text-soft">{app.company_name || "Unknown Company"}</span>
                </span>
                <span className="hidden text-sm text-faint tabular-nums sm:block">{day(app.created_at)}</span>
                <span className="flex justify-end sm:w-24"><Tag tone={tone[app.status]}>{word(app.status)}</Tag></span>
              </Link>
            </li>)}</ul>}
      </Panel>
      </div>

      <div className="space-y-6">
        <Panel aria-labelledby="strength">
          <PanelHeader id="strength" title="Profile strength" />
          {loading ? <div className="p-5"><Placeholder className="h-40" /></div>
            : !profile ? <Failed what="Your profile" retry={load} />
            : <div className="space-y-5 px-5 pb-5 pt-3">
                <Ring value={strength} />
                {strength < 100 && <ul className="space-y-2.5 text-sm">{checks.map(c => <li key={c.name} className="flex items-center gap-2.5">
                  <span aria-hidden className={cn("grid size-[18px] shrink-0 place-items-center rounded-full", c.done ? "bg-good-tint text-good" : "border border-line-strong")}>{c.done && <Check size={12} strokeWidth={2.5} />}</span>
                  <span className={c.done ? "text-soft" : ""}>{c.name}</span>
                  {c.done ? <span className="sr-only">added</span> : <span className="ml-auto text-xs text-faint">Missing</span>}
                </li>)}</ul>}
                <p className="border-t border-line pt-4 text-sm text-soft">{next}</p>
                <ButtonLink to="/dashboard/profile" className="w-full">Improve Profile</ButtonLink>
              </div>}
        </Panel>
      </div>
    </div>
    </Foot>
  </div>;
}
