import { useState } from "react";
import { Link } from "react-router-dom";
import { ChevronRight, Plus } from "lucide-react";
import CompanyLayout from "./CompanyLayout";
import { useJobs } from "./JobsContext";
import { JobForm } from "./JobForm";
import { EmptyState, Notice, PageHeader, Panel, Placeholder, Tabs, Tag } from "../../components/system";
import { Modal } from "../../components/system/Modal";
import { button, chip } from "../../components/system/styles";
import { deadlineText } from "../../lib/datetime";

export default function JobPostings(): JSX.Element {
  const { jobs, createJob, loading, error } = useJobs();
  const [showModal, setShowModal] = useState<boolean>(false);
  const [show, setShow] = useState("");
  const open = jobs.filter((job) => job.status === "Open").length;
  const list = jobs.filter((job) => !show || (job.status === "Open") === (show === "open"));

  return (
    <CompanyLayout>
      <div className="mx-auto max-w-7xl space-y-6">
        <PageHeader title="Job Postings" text="Your open and closed vacancies.">
          <button type="button" onClick={() => setShowModal(true)} className={button.primary}><Plus size={16} aria-hidden />Create Job</button>
        </PageHeader>

        {loading && jobs.length === 0 && <div role="status"><span className="sr-only">Loading job postings...</span><Placeholder className="h-56" /></div>}
        {!loading && error && jobs.length === 0 && <Notice tone="bad">{error}</Notice>}
        {!loading && !error && jobs.length === 0 && <EmptyState title="No job postings yet.">Create your first job to receive applications.</EmptyState>}

        {open > 0 && open < jobs.length && <Tabs label="Job status" active={show} go={setShow} items={[["", `All (${jobs.length})`], ["open", `Open (${open})`], ["closed", `Closed (${jobs.length - open})`]]} />}
        {list.length > 0 && (
          <Panel>
            <ul className="divide-y divide-line">
              {list.map((job) => (
                <li key={job.id}>
                  <Link to={`/company/job-postings/${job.id}`} className="rc-focus group flex items-center gap-4 px-5 py-4 transition-colors first:rounded-t-xl hover:bg-sunken/60">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-x-3 gap-y-1"><h2 className="font-medium [overflow-wrap:anywhere]">{job.title}</h2><Tag tone={job.status === "Open" ? "good" : "neutral"}>{job.status}</Tag></div>
                      <span className="mt-1 block text-sm text-soft">{job.location} · {job.type} · {job.vacancies} {job.vacancies === 1 ? "vacancy" : "vacancies"}{job.deadline !== "Not Set" && ` · apply by ${deadlineText(job.deadline, job.closesAt, job.deadlineTimezone)}`}</span>
                      {job.skills.length > 0 && <span className="mt-2.5 flex flex-wrap gap-1.5"><span className="sr-only">Required skills: </span>{job.skills.slice(0, 8).map((skill, i) => <span key={i} className={chip}>{skill}</span>)}{job.skills.length > 8 && <span className="py-1 text-xs text-faint">{job.skills.length - 8} more</span>}</span>}
                    </div>
                    <span className="shrink-0 text-right"><span className="block text-lg font-semibold tabular-nums">{job.applicants}</span><span className="text-xs text-faint">{job.applicants === 1 ? "applicant" : "applicants"}</span></span>
                    <ChevronRight size={16} aria-hidden className="shrink-0 text-faint" />
                  </Link>
                </li>
              ))}
            </ul>
          </Panel>
        )}

        {showModal && (
          <Modal title="Create New Job" size="lg" closeLabel="Close" onClose={() => setShowModal(false)}>
            <JobForm
              cancel={() => setShowModal(false)}
              save={async (input) => {
                await createJob({ ...input, status: "Open" });
                setShowModal(false);
              }}
            />
          </Modal>
        )}
      </div>
    </CompanyLayout>
  );
}
