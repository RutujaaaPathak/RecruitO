import { useCallback, useEffect, useMemo, useState } from "react";
import TestBuilder from "./TestBuilder";
import { Link } from "react-router-dom";
import { BrainCircuit, ChevronRight, FileText, Plus, Search, Sparkles, X } from "lucide-react";
import CompanyLayout from "./CompanyLayout";
import {
  Assessment,
  SimpleJobStage,
  SimpleJobStatus,
  SimpleAssessmentType,
  assessmentStatusBadgeClass,
  createSimpleAssessment,
  formatDateTime,
  getSimpleAssessmentJob,
  listAssessments,
  resumeSimpleAssessmentJob,
} from "../../lib/assessments";
import { api } from "../../lib/api";
import { EmptyState, Notice, PageHeader, Panel } from "../../components/system";
import { Modal } from "../../components/system/Modal";
import { badge, button, field  } from "../../components/system/styles";

interface ApplicationOut {
  user_id: number;
  applicant_name?: string | null;
  applicant_email?: string | null;
  job_title?: string | null;
}

interface CandidateOption {
  user_id: number;
  name: string;
  email: string;
  jobTitle: string;
}

interface SimpleFormState {
  title: string;
  questionCount: string;
  testDate: string;
  testTime: string;
}

const emptySimpleForm = (): SimpleFormState => ({
  title: "",
  questionCount: "10",
  testDate: "",
  testTime: "",
});

function buildCandidatePool(applications: ApplicationOut[]): CandidateOption[] {
  const byUser = new Map<number, CandidateOption>();
  for (const application of applications) {
    if (byUser.has(application.user_id)) continue;
    byUser.set(application.user_id, {
      user_id: application.user_id,
      name: application.applicant_name || "Candidate",
      email: application.applicant_email || "",
      jobTitle: application.job_title || "Unknown role",
    });
  }
  return [...byUser.values()].sort((a, b) => a.name.localeCompare(b.name));
}

function toUtcNaiveString(date: string, time: string): string {
  return new Date(`${date}T${time}`).toISOString().slice(0, 19);
}

const inputClass = field;

interface TrackedSimpleJob {
  jobId: number;
  title: string;
  questionCount: number;
  candidateCount: number;
  status: SimpleJobStatus;
  stage: SimpleJobStage;
  error: string | null;
}

const SIMPLE_JOBS_STORAGE_KEY = "recruito.simpleGenerationJobs";

const SIMPLE_STEP_LABELS: Array<{ stage: SimpleJobStage; label: string }> = [
  { stage: "requested", label: "Assessment creation requested" },
  { stage: "generating", label: "Generating questions" },
  { stage: "validating", label: "Validating questions" },
  { stage: "assigning", label: "Assigning candidates" },
  { stage: "completed", label: "Completed" },
];

function loadTrackedJobs(): TrackedSimpleJob[] {
  try {
    const raw = window.localStorage.getItem(SIMPLE_JOBS_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? (parsed as TrackedSimpleJob[]) : [];
  } catch {
    return [];
  }
}

function isActiveSimpleJob(job: TrackedSimpleJob): boolean {
  return job.status === "queued" || job.status === "running";
}

function simpleJobLabel(status: SimpleJobStatus, stage: SimpleJobStage): string {
  if (status === "succeeded") return "Completed";
  if (status === "failed" || status === "cancelled") return "Failed";
  return SIMPLE_STEP_LABELS.find((step) => step.stage === stage)?.label ?? "Queued";
}

function SimpleJobProgressCard({
  job,
  onRetry,
  onDismiss,
}: {
  job: TrackedSimpleJob;
  onRetry: (jobId: number) => void;
  onDismiss: (jobId: number) => void;
}) {
  const failed = job.status === "failed" || job.status === "cancelled";
  const complete = job.status === "succeeded";
  const currentIndex = SIMPLE_STEP_LABELS.findIndex(
    (step) => step.stage === job.stage
  );

  return (
    <div className="rounded-xl border border-line bg-surface p-5 space-y-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="font-semibold text-ink">{job.title}</p>
          <p className="text-xs text-soft">
            {job.questionCount} questions · {job.candidateCount} candidate
            {job.candidateCount === 1 ? "" : "s"} · {simpleJobLabel(job.status, job.stage)}
          </p>
        </div>
        {!isActiveSimpleJob(job) && (
          <button
            onClick={() => onDismiss(job.jobId)}
            aria-label="Dismiss job"
            className="text-faint hover:text-ink"
          >
            <X size={16} />
          </button>
        )}
      </div>

      <div className="space-y-2">
        {SIMPLE_STEP_LABELS.map((step, index) => {
          const done = complete || index < currentIndex;
          const active = index === currentIndex && isActiveSimpleJob(job);
          return (
            <div key={step.stage} className="flex items-center gap-3 text-sm">
              <span
                className={`h-2.5 w-2.5 rounded-full ${
                  done
                    ? "bg-good"
                    : active
                      ? "bg-brand animate-pulse"
                      : "bg-line-strong"
                }`}
              />
              <span
                className={
                  done || active
                    ? "text-ink"
                    : "text-soft"
                }
              >
                {step.label}
              </span>
            </div>
          );
        })}
      </div>

      {failed && (
        <div className="space-y-2">
          <p className="text-sm text-bad">
            {job.error ?? "Generation failed. No assessment or assignments were created."}
          </p>
          <button
            onClick={() => onRetry(job.jobId)}
            className={button.primary}
          >
            Retry generation
          </button>
        </div>
      )}
      {complete && (
        <p className="text-sm text-good">
          Assessment published and candidates notified.
        </p>
      )}
    </div>
  );
}

export default function Assessments() {
  const [builder, setBuilder] = useState(false);

  const [assessments, setAssessments] = useState<Assessment[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const [showCreate, setShowCreate] = useState<boolean>(false);
  const [step, setStep] = useState<1 | 2>(1);
  const [selectedType, setSelectedType] =
    useState<SimpleAssessmentType>("aptitude");
  const [form, setForm] = useState<SimpleFormState>(emptySimpleForm());
  const [formError, setFormError] = useState<string | null>(null);
  const [creating, setCreating] = useState<boolean>(false);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);
  const [trackedJobs, setTrackedJobs] = useState<TrackedSimpleJob[]>(() =>
    loadTrackedJobs()
  );

  const [allCandidates, setAllCandidates] = useState<CandidateOption[]>([]);
  const [candidatesLoading, setCandidatesLoading] = useState<boolean>(false);
  const [candidateSearch, setCandidateSearch] = useState<string>("");
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());

  const loadAssessments = useCallback(async (): Promise<void> => {
    try {
      const data = await listAssessments();
      setAssessments(data);
      setError(null);
    } catch (e) {
      setError(
        e instanceof Error ? e.message : "Failed to load assessments"
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAssessments();
  }, [loadAssessments]);

  useEffect(() => {
    window.localStorage.setItem(
      SIMPLE_JOBS_STORAGE_KEY,
      JSON.stringify(trackedJobs)
    );
  }, [trackedJobs]);

  const refreshSimpleJobs = useCallback(async (): Promise<void> => {
    const stored = loadTrackedJobs();
    const active = stored.filter(isActiveSimpleJob);
    if (active.length === 0) return;

    let completed = false;
    const refreshed = await Promise.all(
      active.map(async (tracked) => {
        try {
          const job = await getSimpleAssessmentJob(tracked.jobId);
          if (job.status === "succeeded") completed = true;
          return {
            ...tracked,
            status: job.status,
            stage: job.stage,
            error: job.error,
          };
        } catch {
          return tracked;
        }
      })
    );
    const byId = new Map(refreshed.map((job) => [job.jobId, job]));
    setTrackedJobs((previous) =>
      previous.map((job) => byId.get(job.jobId) ?? job)
    );
    if (completed) await loadAssessments();
  }, [loadAssessments]);

  const hasActiveSimpleJobs = trackedJobs.some(isActiveSimpleJob);

  useEffect(() => {
    if (!hasActiveSimpleJobs) return;
    void refreshSimpleJobs();
    const interval = window.setInterval(() => {
      void refreshSimpleJobs();
    }, 2500);
    return () => window.clearInterval(interval);
  }, [hasActiveSimpleJobs, refreshSimpleJobs]);

  const loadCandidates = useCallback(async (): Promise<void> => {
    setCandidatesLoading(true);
    setFormError(null);
    try {
      const applications = await api.get<ApplicationOut[]>("/applications");
      setAllCandidates(buildCandidatePool(applications));
    } catch (e) {
      setFormError(
        e instanceof Error ? e.message : "Failed to load candidates"
      );
    } finally {
      setCandidatesLoading(false);
    }
  }, []);

  const filteredCandidates = useMemo(() => {
    const query = candidateSearch.trim().toLowerCase();
    if (!query) return allCandidates;
    return allCandidates.filter((candidate) =>
      `${candidate.name} ${candidate.email} ${candidate.jobTitle}`
        .toLowerCase()
        .includes(query)
    );
  }, [allCandidates, candidateSearch]);

  const allVisibleSelected =
    filteredCandidates.length > 0 &&
    filteredCandidates.every((candidate) => selectedIds.has(candidate.user_id));

  const openCreate = (): void => {
    setStep(1);
    setSelectedType("aptitude");
    setForm(emptySimpleForm());
    setFormError(null);
    setAllCandidates([]);
    setCandidateSearch("");
    setSelectedIds(new Set());
    setShowCreate(true);
  };

  const closeCreate = (): void => {
    if (creating) return;
    setShowCreate(false);
  };

  const updateForm = (key: keyof SimpleFormState, value: string): void => {
    setForm((prev) => ({ ...prev, [key]: value }));
  };

  const handleContinue = (): void => {
    const questionCount = Number(form.questionCount);
    if (!form.title.trim()) {
      setFormError("Enter a test title.");
      return;
    }
    if (
      !Number.isInteger(questionCount) ||
      questionCount < 1 ||
      questionCount > 20
    ) {
      setFormError("Number of questions must be between 1 and 20.");
      return;
    }
    if (!form.testDate || !form.testTime) {
      setFormError("Choose a test date and time.");
      return;
    }
    const startsAt = new Date(`${form.testDate}T${form.testTime}`);
    if (Number.isNaN(startsAt.getTime()) || startsAt.getTime() <= Date.now()) {
      setFormError("Test date and time must be in the future.");
      return;
    }
    setFormError(null);
    setStep(2);
    void loadCandidates();
  };

  const toggleCandidate = (userId: number): void => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(userId)) next.delete(userId);
      else next.add(userId);
      return next;
    });
  };

  const toggleAllVisible = (): void => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      for (const candidate of filteredCandidates) {
        if (allVisibleSelected) next.delete(candidate.user_id);
        else next.add(candidate.user_id);
      }
      return next;
    });
  };

  const handleCreate = async (): Promise<void> => {
    if (selectedIds.size === 0) {
      setFormError("Select at least one candidate.");
      return;
    }

    setCreating(true);
    setFormError(null);
    try {
      const requestedCount = Number(form.questionCount);
      const candidateIds = [...selectedIds].sort((a, b) => a - b);
      const job = await createSimpleAssessment({
        title: form.title.trim(),
        assessment_type: selectedType,
        question_count: requestedCount,
        starts_at: toUtcNaiveString(form.testDate, form.testTime),
        candidate_ids: candidateIds,
      });
      setTrackedJobs((previous) => [
        {
          jobId: job.id,
          title: form.title.trim(),
          questionCount: requestedCount,
          candidateCount: candidateIds.length,
          status: job.status,
          stage: job.stage,
          error: job.error,
        },
        ...previous,
      ]);
      setShowCreate(false);
      setSuccessMessage(
        `${form.title.trim()} was requested. Generation continues in the background; you can leave this page and return to the progress panel.`
      );
    } catch (e) {
      setFormError(
        e instanceof Error
          ? e.message
          : "Failed to request test creation. Nothing was generated."
      );
    } finally {
      setCreating(false);
    }
  };

  const retrySimpleJob = async (jobId: number): Promise<void> => {
    try {
      const job = await resumeSimpleAssessmentJob(jobId);
      setTrackedJobs((previous) =>
        previous.map((tracked) =>
          tracked.jobId === jobId
            ? {
                ...tracked,
                status: job.status,
                stage: job.stage,
                error: job.error,
              }
            : tracked
        )
      );
      void refreshSimpleJobs();
    } catch (e) {
      setError(
        e instanceof Error ? e.message : "Failed to retry generation job"
      );
    }
  };

  const dismissSimpleJob = (jobId: number): void => {
    setTrackedJobs((previous) =>
      previous.filter((tracked) => tracked.jobId !== jobId)
    );
  };

  return (
    <CompanyLayout>
      <div className="mx-auto max-w-7xl space-y-6">
        <PageHeader title="Assessments" text="Build a test with up to five rounds, or let AI write a quick multiple-choice test.">
          <button type="button" className={button.secondary} onClick={openCreate}><Sparkles size={16} aria-hidden />Quick MCQ test</button>
          <button type="button" className={button.primary} aria-expanded={builder} onClick={() => setBuilder(!builder)}>{builder ? "Close builder" : <><Plus size={16} aria-hidden />Create Test</>}</button>
        </PageHeader>
        {builder && <TestBuilder/>}

        {successMessage && (
          <Notice tone="good" onDismiss={() => setSuccessMessage(null)} dismissLabel="Dismiss message">{successMessage}</Notice>
        )}

        {trackedJobs.length > 0 && (
          <section className="space-y-4">
            <div>
              <h3 className="text-[15px] font-semibold tracking-[-0.01em]">
                Generation progress
              </h3>
              <p className="text-sm text-soft">
                These jobs survive navigation and page reloads.
              </p>
            </div>
            <div className="grid md:grid-cols-2 gap-4">
              {trackedJobs.map((job) => (
                <SimpleJobProgressCard
                  key={job.jobId}
                  job={job}
                  onRetry={(jobId) => void retrySimpleJob(jobId)}
                  onDismiss={dismissSimpleJob}
                />
              ))}
            </div>
          </section>
        )}

        {loading && (
          <p className="text-soft">
            Loading assessments...
          </p>
        )}

        {!loading && error && (
          <Notice tone="bad">{error}</Notice>
        )}

        {!loading && !error && assessments.length === 0 && (
          <EmptyState title="No assessments yet.">Create your first assessment.</EmptyState>
        )}

        {!loading && !error && assessments.length > 0 && (
          <Panel>
            <ul className="divide-y divide-line">
              {assessments.map((assessment) => (
                <li key={assessment.id}>
                  <Link to={`/company/assessments/${assessment.id}`} className="rc-focus flex items-center gap-4 px-5 py-4 transition-colors hover:bg-sunken/60">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-x-3 gap-y-1"><h2 className="font-medium [overflow-wrap:anywhere]">{assessment.title}</h2><span className={`${badge} capitalize ${assessmentStatusBadgeClass(assessment.status)}`}>{assessment.status}</span></div>
                      <span className="mt-1.5 flex flex-wrap gap-x-5 gap-y-0.5 text-sm text-soft">
                        <span>{assessment.duration_minutes != null ? `${assessment.duration_minutes} minutes` : "No time limit"}</span>
                        <span>{assessment.starts_at && assessment.ends_at ? `Open ${formatDateTime(assessment.starts_at)} to ${formatDateTime(assessment.ends_at)}` : assessment.starts_at ? `Opens ${formatDateTime(assessment.starts_at)}` : assessment.ends_at ? `Closes ${formatDateTime(assessment.ends_at)}` : "No opening or closing time"}</span>
                        <span className="text-faint">Created {formatDateTime(assessment.created_at)}</span>
                      </span>
                    </div>
                    <ChevronRight size={16} aria-hidden className="shrink-0 text-faint" />
                  </Link>
                </li>
              ))}
            </ul>
          </Panel>
        )}

        {showCreate && (
          <Modal title="Create Test" text={`Step ${step} of 2: ${step === 1 ? "Test details" : "Assign candidates"}`} size="lg" busy={creating} onClose={closeCreate}>
              {step === 1 && (
                <>
                  <div className="grid md:grid-cols-2 gap-4">
                    <button
                      type="button"
                      onClick={() => setSelectedType("aptitude")}
                      className={`p-5 rounded-lg border text-left transition ${
                        selectedType === "aptitude"
                          ? "border-brand bg-brand-tint"
                          : "border-line hover:border-line-strong"
                      }`}
                    >
                      <BrainCircuit className="text-brand-ink mb-3" />
                      <h4 className="font-semibold text-ink">
                        Aptitude
                      </h4>
                      <p className="text-xs text-soft mt-1">
                        Quantitative, logical, and verbal MCQs.
                      </p>
                    </button>
                    <button
                      type="button"
                      onClick={() => setSelectedType("technical_mcq")}
                      className={`p-5 rounded-lg border text-left transition ${
                        selectedType === "technical_mcq"
                          ? "border-brand bg-brand-tint"
                          : "border-line hover:border-line-strong"
                      }`}
                    >
                      <FileText className="text-brand-ink mb-3" />
                      <h4 className="font-semibold text-ink">
                        Technical MCQ
                      </h4>
                      <p className="text-xs text-soft mt-1">
                        Programming, data structures, SQL, and systems.
                      </p>
                    </button>
                  </div>

                  <div className="space-y-4">
                    <label className="block space-y-2">
                      <span className="text-sm font-medium text-ink">
                        Test title
                      </span>
                      <input
                        type="text"
                        value={form.title}
                        onChange={(e) => updateForm("title", e.target.value)}
                        placeholder="e.g. Backend Screening"
                        className={inputClass}
                      />
                    </label>

                    <label className="block space-y-2">
                      <span className="text-sm font-medium text-ink">
                        Number of questions
                      </span>
                      <input
                        type="number"
                        min={1}
                        max={20}
                        value={form.questionCount}
                        onChange={(e) =>
                          updateForm("questionCount", e.target.value)
                        }
                        className={inputClass}
                      />
                    </label>

                    <div className="grid md:grid-cols-2 gap-4">
                      <label className="block space-y-2">
                        <span className="text-sm font-medium text-ink">
                          Test date
                        </span>
                        <input
                          type="date"
                          value={form.testDate}
                          onChange={(e) => updateForm("testDate", e.target.value)}
                          className={inputClass}
                        />
                      </label>
                      <label className="block space-y-2">
                        <span className="text-sm font-medium text-ink">
                          Test time
                        </span>
                        <input
                          type="time"
                          value={form.testTime}
                          onChange={(e) => updateForm("testTime", e.target.value)}
                          className={inputClass}
                        />
                      </label>
                    </div>
                  </div>

                  <button
                    onClick={handleContinue}
                    className={button.primary + " w-full"}
                  >
                    Continue to candidates
                  </button>
                </>
              )}

              {step === 2 && (
                <>
                  <div className="relative">
                    <Search
                      size={16}
                      className="absolute left-3 top-1/2 -translate-y-1/2 text-faint pointer-events-none"
                    />
                    <input
                      type="text"
                      value={candidateSearch}
                      onChange={(e) => setCandidateSearch(e.target.value)}
                      placeholder="Search by name, email, or role"
                      className={`${inputClass} pl-9`}
                    />
                  </div>

                  <div className="max-h-72 overflow-y-auto rounded-lg border border-line divide-y divide-line">
                    {candidatesLoading ? (
                      <p className="p-4 text-sm text-soft">
                        Loading candidates...
                      </p>
                    ) : filteredCandidates.length === 0 ? (
                      <p className="p-4 text-sm text-soft">
                        No candidates found. Candidates appear once they apply to
                        your jobs.
                      </p>
                    ) : (
                      <>
                        <label className="flex items-center gap-3 p-3 hover:bg-sunken/60 cursor-pointer">
                          <input
                            type="checkbox"
                            checked={allVisibleSelected}
                            onChange={toggleAllVisible}
                            className="h-4 w-4 shrink-0 accent-brand"
                          />
                          <span className="text-sm font-medium text-ink">
                            Select all {filteredCandidates.length} shown
                          </span>
                        </label>
                        {filteredCandidates.map((candidate) => (
                          <label
                            key={candidate.user_id}
                            className="flex items-start gap-3 p-3 hover:bg-sunken/60 cursor-pointer"
                          >
                            <input
                              type="checkbox"
                              checked={selectedIds.has(candidate.user_id)}
                              onChange={() => toggleCandidate(candidate.user_id)}
                              className="mt-1 h-4 w-4 shrink-0 accent-brand"
                            />
                            <span className="min-w-0">
                              <span className="block text-sm font-medium text-ink">
                                {candidate.name}
                              </span>
                              <span className="block text-xs text-soft">
                                {candidate.email}
                              </span>
                              <span className="block text-xs text-soft">
                                {candidate.jobTitle}
                              </span>
                            </span>
                          </label>
                        ))}
                      </>
                    )}
                  </div>

                  <div className="flex items-center justify-between gap-3">
                    <button
                      onClick={() => {
                        setStep(1);
                        setFormError(null);
                      }}
                      disabled={creating}
                      className={button.secondary}
                    >
                      Back
                    </button>
                    <p className="text-sm text-soft">
                      {selectedIds.size} selected
                    </p>
                  </div>

                  <button
                    onClick={handleCreate}
                    disabled={creating || selectedIds.size === 0}
                    className={button.primary + " w-full"}
                  >
                    {creating
                      ? "Requesting generation..."
                      : `Create and assign (${selectedIds.size})`}
                  </button>
                </>
              )}

              {formError && (
                <p className="text-sm text-bad text-center">
                  {formError}
                </p>
              )}
          </Modal>
        )}
      </div>
    </CompanyLayout>
  );
}
