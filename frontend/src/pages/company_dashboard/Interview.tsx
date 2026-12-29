import { useState, useEffect } from "react";
import { api } from "../../lib/api";
import CompanyLayout from "./CompanyLayout";
import InterviewDetails from "./InterviewDetails";
import { useAccess } from "./hiring/shared";
import Workspace from "./hiring/Interviews";
import { EmptyState, Notice, PageHeader, Panel, Tag } from "../../components/system";
import { button, heading, stateTone } from "../../components/system/styles";

import { Availability, Planner, ScheduleActions } from "../../components/InterviewSchedule";
interface ApiInterview {
  version: number;
  round_number: number;
  response: string;
  interview_preferences?: {duration:number; panel?:number[]; buffer?:number; warnings:number; max_warnings:number; auto_terminate:boolean; min_score:number; mode:string};
  id: number;
  application_id: number;
  job_id: number;
  user_id: number;
  scheduled_at: string | null;
  status: string;
  notes: string | null;
  score: number | null;
  created_at: string;
  job_title: string | null;
  company_name: string | null;
  applicant_name: string | null;
  applicant_email: string | null;
  applicant_phone: string | null;
}

/** With hiring teams this list is one tab of the interviews workspace. Without them it stays the whole page. */
export default function InterviewPage() {
  const { access, loading } = useAccess();
  if (access) return <Workspace />;
  return <CompanyLayout>{loading ? <p className="text-soft">Loading interviews...</p> : <div className="mx-auto max-w-7xl"><InterviewList page /></div>}</CompanyLayout>;
}

export function InterviewList({ page }: { page?: boolean }) {
  const [interviews, setInterviews] = useState<ApiInterview[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<ApiInterview | null>(null);

  const loadInterviews = () => {
    setLoading(true);
    setError(null);
    api
      .get<ApiInterview[]>("/interviews")
      .then((data) => {
        setInterviews(Array.isArray(data) ? data : []);
        setError(null);
      })
      .catch((e) => {
        setError(e instanceof Error ? e.message : "Failed to load interviews");
        setInterviews([]);
      })
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadInterviews();
  }, []);

  const handleUpdated = () => {
    setSelected(null);
    loadInterviews();
  };

  const formatDate = (d: string | null) => {
    if (!d) return "Not scheduled";
    const date = new Date(d);
    return date.toLocaleString(undefined, { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" });
  };

  return (
    <div className="space-y-6">
      {page ? <PageHeader title="Interview Management" /> : <h2 className="text-[17px] font-semibold tracking-[-0.015em]">Interview Management</h2>}
      <Availability company/>
      {loading && <p role="status" className="text-sm text-soft">Loading interviews...</p>}

      {!loading && error && (
        <Notice tone="bad">{error} <button type="button" onClick={loadInterviews} className="rc-focus rounded font-medium underline underline-offset-4">Retry</button></Notice>
      )}

      {!loading && !error && interviews.length === 0 && (
        <EmptyState title="No interviews scheduled yet.">Schedule one from the Applicants page.</EmptyState>
      )}

      {!loading && !error && interviews.length > 0 && (
        <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 lg:grid-cols-2">
          {interviews.map((interview) => (
            <Panel key={interview.id} aria-label={`Interview with ${interview.applicant_name || "Candidate"}`} className="min-w-0 space-y-4 p-5 text-sm">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <h3 className={heading}>{interview.applicant_name || "Candidate"}</h3>
                  <p className="mt-0.5 text-soft">{interview.job_title || "Untitled Job"}</p>
                </div>
                <Tag tone={stateTone[interview.status] ?? "info"}><span className="capitalize">{interview.status}</span></Tag>
              </div>
              <div className="space-y-1 text-soft">
                <p className="font-medium text-ink tabular-nums">{formatDate(interview.scheduled_at)}</p>
                {interview.applicant_email && <p className="[overflow-wrap:anywhere]">{interview.applicant_email}{interview.applicant_phone && ` · ${interview.applicant_phone}`}</p>}
                {interview.notes && <p className="line-clamp-2 text-faint">{interview.notes}</p>}
              </div>
              <div>
                <ScheduleActions meeting={interview} refresh={loadInterviews}/>
                {interview.status==="scheduled" && <Planner application={interview.application_id} meeting={interview} done={loadInterviews}/>}
              </div>
              <button type="button" onClick={() => setSelected(interview)} className={button.secondary}>View Details</button>
            </Panel>
          ))}
        </div>
      )}

      {selected && <InterviewDetails interview={selected} onClose={() => setSelected(null)} onUpdated={handleUpdated} />}
    </div>
  );
}
