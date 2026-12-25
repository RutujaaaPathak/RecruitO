import { useCallback, useEffect, useMemo, useState } from "react";
import TestBuilder from "./TestBuilder";
import { useNavigate } from "react-router-dom";
import { BrainCircuit, ClipboardList, FileText, Plus, Search, X } from "lucide-react";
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

const inputClass = `
  w-full p-3 rounded-xl border
  bg-white text-gray-900
  dark:bg-gray-800 dark:text-white
  border-gray-300 dark:border-gray-700
  outline-none focus:ring-2 focus:ring-indigo-500
`;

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
    <div className="rounded-2xl border border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 p-5 space-y-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="font-semibold text-gray-900 dark:text-white">{job.title}</p>
          <p className="text-xs text-gray-500 dark:text-gray-400">
            {job.questionCount} questions · {job.candidateCount} candidate
            {job.candidateCount === 1 ? "" : "s"} · {simpleJobLabel(job.status, job.stage)}
          </p>
        </div>
        {!isActiveSimpleJob(job) && (
          <button
            onClick={() => onDismiss(job.jobId)}
            aria-label="Dismiss job"
            className="text-gray-400 hover:text-gray-700 dark:hover:text-gray-200"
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
                    ? "bg-green-500"
                    : active
                      ? "bg-indigo-500 animate-pulse"
                      : "bg-gray-300 dark:bg-gray-700"
                }`}
              />
              <span
                className={
                  done || active
                    ? "text-gray-900 dark:text-white"
                    : "text-gray-500 dark:text-gray-400"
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
          <p className="text-sm text-red-600 dark:text-red-400">
            {job.error ?? "Generation failed. No assessment or assignments were created."}
          </p>
          <button
            onClick={() => onRetry(job.jobId)}
            className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-sm font-medium"
          >
            Retry generation
          </button>
        </div>
      )}
      {complete && (
        <p className="text-sm text-green-600 dark:text-green-400">
          Assessment published and candidates notified.
        </p>
      )}
    </div>
  );
}

export default function Assessments() {
  const navigate = useNavigate();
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
      <div className="max-w-6xl mx-auto space-y-10">
        <div className="flex items-center justify-between">
          <h2 className="text-3xl font-bold text-gray-900 dark:text-white">
            Assessments
          </h2>
        </div>

        <div className="relative overflow-hidden rounded-3xl border border-indigo-200 bg-gradient-to-r from-indigo-600 via-violet-600 to-fuchsia-600 p-8 text-white shadow-lg">
          <div className="max-w-2xl">
            <p className="text-sm font-medium text-indigo-100">
              Company assessments
            </p>
            <h3 className="mt-2 text-2xl font-bold">
              Create a hiring assessment
            </h3>
            <p className="mt-2 text-sm text-indigo-100">
              Configure any of five rounds or use quick creation for AI-generated MCQs.
            </p>
          </div>
          <button
            onClick={()=>setBuilder(!builder)}
            className="mt-6 inline-flex items-center gap-2 rounded-xl bg-white px-6 py-3 font-semibold text-indigo-700 shadow-md transition hover:bg-indigo-50"
          >
            <Plus size={18} />
            {builder ? "Close builder" : "Create Test"}
          </button>
          <button className="mx-4 mt-4 underline" onClick={openCreate}>Quick MCQ test</button>
        </div>
        {builder && <TestBuilder/>}

        {successMessage && (
          <div className="flex items-center justify-between p-4 rounded-xl text-sm bg-green-500/10 border border-green-500/20 text-green-600 dark:text-green-400">
            <span>{successMessage}</span>
            <button
              onClick={() => setSuccessMessage(null)}
              aria-label="Dismiss message"
            >
              <X size={16} />
            </button>
          </div>
        )}

        {trackedJobs.length > 0 && (
          <section className="space-y-4">
            <div>
              <h3 className="text-xl font-semibold text-gray-900 dark:text-white">
                Generation progress
              </h3>
              <p className="text-sm text-gray-500 dark:text-gray-400">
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
          <p className="text-gray-500 dark:text-gray-400">
            Loading assessments...
          </p>
        )}

        {!loading && error && (
          <div className="p-4 rounded-xl text-sm bg-red-500/10 border border-red-500/20 text-red-600 dark:text-red-400">
            {error}
          </div>
        )}

        {!loading && !error && assessments.length === 0 && (
          <p className="text-gray-500 dark:text-gray-400">
            No assessments yet. Create your first assessment.
          </p>
        )}

        {!loading && !error && assessments.length > 0 && (
          <div className="grid md:grid-cols-2 gap-6">
            {assessments.map((assessment) => (
              <div
                key={assessment.id}
                onClick={() =>
                  navigate(`/company/assessments/${assessment.id}`)
                }
                className="
                  bg-white dark:bg-gray-900
                  border border-gray-200 dark:border-gray-800
                  rounded-2xl p-6 cursor-pointer
                  hover:border-indigo-500 hover:shadow-lg
                  transition-all
                "
              >
                <div className="flex items-center justify-between mb-4">
                  <div className="flex items-center gap-3">
                    <ClipboardList className="text-indigo-500 dark:text-indigo-400" />
                    <h3 className="text-lg font-semibold text-gray-900 dark:text-white">
                      {assessment.title}
                    </h3>
                  </div>

                  <span
                    className={`px-3 py-1 rounded-full text-xs font-medium capitalize ${assessmentStatusBadgeClass(
                      assessment.status
                    )}`}
                  >
                    {assessment.status}
                  </span>
                </div>

                <div className="space-y-1 text-sm text-gray-600 dark:text-gray-400">
                  <p>
                    Duration:
                    <span className="text-gray-900 dark:text-white font-medium ml-2">
                      {assessment.duration_minutes != null
                        ? `${assessment.duration_minutes} minutes`
                        : "Not set"}
                    </span>
                  </p>
                  <p>
                    Window:
                    <span className="text-gray-900 dark:text-white font-medium ml-2">
                      {formatDateTime(assessment.starts_at)} —{" "}
                      {formatDateTime(assessment.ends_at)}
                    </span>
                  </p>
                  <p>
                    Created:
                    <span className="text-gray-900 dark:text-white font-medium ml-2">
                      {formatDateTime(assessment.created_at)}
                    </span>
                  </p>
                </div>
              </div>
            ))}
          </div>
        )}

        {showCreate && (
          <div className="fixed inset-0 bg-black/40 backdrop-blur-sm flex items-center justify-center z-50">
            <div className="
              bg-white dark:bg-gray-900
              w-full max-w-2xl max-h-[90vh] overflow-y-auto
              rounded-2xl p-6
              border border-gray-200 dark:border-gray-800
              shadow-xl space-y-5
            ">
              <div className="flex justify-between items-center">
                <div>
                  <h3 className="text-gray-900 dark:text-white text-lg font-semibold">
                    Create Test
                  </h3>
                  <p className="text-xs text-gray-500 dark:text-gray-400">
                    Step {step} of 2 — {step === 1 ? "Test details" : "Assign candidates"}
                  </p>
                </div>
                <button
                  onClick={closeCreate}
                  disabled={creating}
                  aria-label="Close dialog"
                  className="disabled:opacity-40"
                >
                  <X className="text-gray-500 dark:text-gray-400 hover:text-gray-900 dark:hover:text-white" />
                </button>
              </div>

              {step === 1 && (
                <>
                  <div className="grid md:grid-cols-2 gap-4">
                    <button
                      type="button"
                      onClick={() => setSelectedType("aptitude")}
                      className={`p-5 rounded-xl border text-left transition ${
                        selectedType === "aptitude"
                          ? "border-indigo-500 bg-indigo-50 dark:bg-indigo-900/20"
                          : "border-gray-200 dark:border-gray-800 hover:border-indigo-400"
                      }`}
                    >
                      <BrainCircuit className="text-indigo-500 mb-3" />
                      <h4 className="font-semibold text-gray-900 dark:text-white">
                        Aptitude
                      </h4>
                      <p className="text-xs text-gray-500 dark:text-gray-400 mt-1">
                        Quantitative, logical, and verbal MCQs.
                      </p>
                    </button>
                    <button
                      type="button"
                      onClick={() => setSelectedType("technical_mcq")}
                      className={`p-5 rounded-xl border text-left transition ${
                        selectedType === "technical_mcq"
                          ? "border-indigo-500 bg-indigo-50 dark:bg-indigo-900/20"
                          : "border-gray-200 dark:border-gray-800 hover:border-indigo-400"
                      }`}
                    >
                      <FileText className="text-indigo-500 mb-3" />
                      <h4 className="font-semibold text-gray-900 dark:text-white">
                        Technical MCQ
                      </h4>
                      <p className="text-xs text-gray-500 dark:text-gray-400 mt-1">
                        Programming, data structures, SQL, and systems.
                      </p>
                    </button>
                  </div>

                  <div className="space-y-4">
                    <label className="block space-y-2">
                      <span className="text-sm font-medium text-gray-700 dark:text-gray-300">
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
                      <span className="text-sm font-medium text-gray-700 dark:text-gray-300">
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
                        <span className="text-sm font-medium text-gray-700 dark:text-gray-300">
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
                        <span className="text-sm font-medium text-gray-700 dark:text-gray-300">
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
                    className="w-full bg-indigo-600 hover:bg-indigo-700 text-white py-3 rounded-xl font-medium transition"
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
                      className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400 dark:text-gray-500 pointer-events-none"
                    />
                    <input
                      type="text"
                      value={candidateSearch}
                      onChange={(e) => setCandidateSearch(e.target.value)}
                      placeholder="Search by name, email, or role"
                      className={`${inputClass} pl-9`}
                    />
                  </div>

                  <div className="max-h-72 overflow-y-auto rounded-xl border border-gray-200 dark:border-gray-800 divide-y divide-gray-200 dark:divide-gray-800">
                    {candidatesLoading ? (
                      <p className="p-4 text-sm text-gray-500 dark:text-gray-400">
                        Loading candidates...
                      </p>
                    ) : filteredCandidates.length === 0 ? (
                      <p className="p-4 text-sm text-gray-500 dark:text-gray-400">
                        No candidates found. Candidates appear once they apply to
                        your jobs.
                      </p>
                    ) : (
                      <>
                        <label className="flex items-center gap-3 p-3 hover:bg-gray-50 dark:hover:bg-gray-800/50 cursor-pointer">
                          <input
                            type="checkbox"
                            checked={allVisibleSelected}
                            onChange={toggleAllVisible}
                            className="h-4 w-4 rounded border-gray-300 dark:border-gray-600 text-indigo-600 focus:ring-indigo-500"
                          />
                          <span className="text-sm font-medium text-gray-700 dark:text-gray-300">
                            Select all {filteredCandidates.length} shown
                          </span>
                        </label>
                        {filteredCandidates.map((candidate) => (
                          <label
                            key={candidate.user_id}
                            className="flex items-start gap-3 p-3 hover:bg-gray-50 dark:hover:bg-gray-800/50 cursor-pointer"
                          >
                            <input
                              type="checkbox"
                              checked={selectedIds.has(candidate.user_id)}
                              onChange={() => toggleCandidate(candidate.user_id)}
                              className="mt-1 h-4 w-4 rounded border-gray-300 dark:border-gray-600 text-indigo-600 focus:ring-indigo-500"
                            />
                            <span className="min-w-0">
                              <span className="block text-sm font-medium text-gray-900 dark:text-white">
                                {candidate.name}
                              </span>
                              <span className="block text-xs text-gray-500 dark:text-gray-400">
                                {candidate.email}
                              </span>
                              <span className="block text-xs text-gray-500 dark:text-gray-400">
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
                      className="px-4 py-2 rounded-lg border border-gray-300 dark:border-gray-700 text-gray-600 dark:text-gray-400 hover:bg-gray-50 dark:hover:bg-gray-800 transition disabled:opacity-60"
                    >
                      Back
                    </button>
                    <p className="text-sm text-gray-500 dark:text-gray-400">
                      {selectedIds.size} selected
                    </p>
                  </div>

                  <button
                    onClick={handleCreate}
                    disabled={creating || selectedIds.size === 0}
                    className="w-full bg-indigo-600 hover:bg-indigo-700 text-white py-3 rounded-xl font-medium transition disabled:opacity-60"
                  >
                    {creating
                      ? "Requesting generation..."
                      : `Create and assign (${selectedIds.size})`}
                  </button>
                </>
              )}

              {formError && (
                <p className="text-sm text-red-600 dark:text-red-400 text-center">
                  {formError}
                </p>
              )}
            </div>
          </div>
        )}
      </div>
    </CompanyLayout>
  );
}
