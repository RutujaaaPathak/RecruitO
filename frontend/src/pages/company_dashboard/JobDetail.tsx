import { useParams, useNavigate } from "react-router-dom";
import RelevanceReview from "./RelevanceReview";
import CompanyLayout from "./CompanyLayout";
import { useJobs } from "./JobsContext";
import { Pencil, Trash2 } from "lucide-react";
import { useState } from "react";
import { ApiJobInput } from "./data";
import { JobForm } from "./JobForm";
import { deadlinePassed, deadlineText } from "../../lib/datetime";
import { BackButton, Facts, Notice, PageHeader, Panel, PanelHeader, Placeholder, Tag } from "../../components/system";
import { ConfirmDelete } from "../../components/system/Modal";
import { button, chip } from "../../components/system/styles";

export default function JobDetail(): JSX.Element {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { jobs, loading, updateJob, deleteJob } = useJobs();

  const jobId = Number(id);
  const job = jobs.find((j) => j.id === jobId);

  const [isEditing, setIsEditing] = useState<boolean>(false);
  const [showDeleteModal, setShowDeleteModal] = useState<boolean>(false);
  const [saving, setSaving] = useState<boolean>(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const back = <BackButton onClick={() => navigate("/company/job-postings")}>Back to Job Postings</BackButton>;

  if (!job) {
    return (
      <CompanyLayout>
        <div className="mx-auto max-w-7xl space-y-5">
          {back}
          {loading ? <><p role="status" className="sr-only">Loading job...</p><Placeholder className="h-16 max-w-md" /><Placeholder className="h-64" /></> : <Notice tone="bad">Job not found.</Notice>}
        </div>
      </CompanyLayout>
    );
  }

  const persist = async (input: Partial<ApiJobInput>) => {
    setSaving(true);
    setActionError(null);
    try {
      await updateJob(job.id, input);
    } catch (e) {
      setActionError(e instanceof Error ? e.message : "Save failed");
    } finally {
      setSaving(false);
    }
  };

  const toggleStatus = async (): Promise<void> => {
    await persist({
      status: job.status === "Open" ? "Closed" : "Open",
    });
  };

  const handleDelete = async (): Promise<void> => {
    setSaving(true);
    setActionError(null);
    try {
      await deleteJob(job.id);
      navigate("/company/job-postings");
    } catch (e) {
      setActionError(e instanceof Error ? e.message : "Delete failed");
      setSaving(false);
    }
  };

  return (
    <CompanyLayout>
      <div className="mx-auto max-w-7xl space-y-6">
        <div className="space-y-3">
          {back}
          <PageHeader title={job.title} text={<Tag tone={job.status === "Open" ? "good" : "neutral"}>{job.status}</Tag>}>
            <button type="button" onClick={() => setShowDeleteModal(true)} className={button.dangerOutline}><Trash2 size={16} aria-hidden />Delete</button>
            <button type="button" onClick={toggleStatus} disabled={saving} className={button.secondary}>{job.status === "Open" ? "Close Job" : "Reopen Job"}</button>
            <button type="button" onClick={() => setIsEditing(!isEditing)} disabled={saving} className={button.primary}><Pencil size={16} aria-hidden />{isEditing ? "Stop editing" : "Edit"}</button>
          </PageHeader>
        </div>

        {actionError && <Notice tone="bad">{actionError}</Notice>}

        {isEditing && (
          <Panel className="p-5">
            <JobForm
              job={job}
              cancel={() => setIsEditing(false)}
              save={async (input) => {
                await updateJob(job.id, input);
                setIsEditing(false);
              }}
            />
          </Panel>
        )}

        {!!job.facts?.notes.length && (
          <Notice tone="warn">
            <p className="font-medium">Candidates cannot see these facts yet</p>
            <ul className="mt-1 list-disc pl-5">{job.facts.notes.map((note) => <li key={note}>{note}</li>)}</ul>
          </Notice>
        )}

        <Panel aria-labelledby="facts">
          <PanelHeader id="facts" title="Job details" />
          <Facts className="px-5 pb-5 pt-2" items={[
            ["Location", job.location],
            ["Employment Type", job.type],
            ["Work Mode", job.facts?.mode ? { remote: "Remote", hybrid: "Hybrid", onsite: "On-site" }[job.facts.mode] : "Not stated"],
            ["Experience", job.experience || "Not stated"],
            ["Salary", job.salary],
            ["Vacancies", job.vacancies],
            ["Applicants", job.applicants],
            ["Posted On", job.postedOn],
            ["Apply By", job.deadline === "Not Set" ? "No deadline" : deadlineText(job.deadline, job.closesAt, job.deadlineTimezone) + (deadlinePassed(job.closesAt) ? ". Applications are closed." : "")],
          ]} />
          <div className="space-y-5 border-t border-line p-5 text-sm">
            <div><h3 className="text-faint">Description</h3><p className="mt-1.5 max-w-[75ch] whitespace-pre-wrap leading-relaxed text-ink [overflow-wrap:anywhere]">{job.description || "No description provided."}</p></div>
            <div><h3 className="text-faint">Required Skills</h3><div className="mt-2 flex flex-wrap gap-1.5">{job.skills.length ? job.skills.map((skill, i) => <span key={i} className={chip}>{skill}</span>) : "Not stated"}</div></div>
          </div>
        </Panel>

        <RelevanceReview key={jobId} jobId={jobId} />
      </div>

      {showDeleteModal && (
        <ConfirmDelete title="Delete Job?" confirm="Confirm Delete" working="Deleting..." busy={saving} onClose={() => setShowDeleteModal(false)} onConfirm={() => void handleDelete()}>
          <p>This action cannot be undone.</p>
          {actionError && <p role="alert" className="text-bad">{actionError}</p>}
        </ConfirmDelete>
      )}
    </CompanyLayout>
  );
}
