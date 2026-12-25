import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Clock3,
  RefreshCw,
  Sparkles,
  X,
  XCircle,
} from "lucide-react";
import {
  AssessmentSection,
  SECTION_TYPE_LABELS,
  formatDateTime,
} from "../../lib/assessments";
import {
  AssessmentGenerationJob,
  AssessmentGenerationJobStatus,
  generateQuestions,
  listGenerationJobs,
} from "../../lib/questions";

type DifficultyPreset = "mixed" | "easy" | "medium" | "hard";

const DIFFICULTY_PRESETS: Record<
  DifficultyPreset,
  { label: string; mix: Record<string, number> }
> = {
  mixed: {
    label: "Mixed (30% easy / 50% medium / 20% hard)",
    mix: { easy: 0.3, medium: 0.5, hard: 0.2 },
  },
  easy: { label: "Easy", mix: { easy: 1, medium: 0, hard: 0 } },
  medium: { label: "Medium", mix: { easy: 0, medium: 1, hard: 0 } },
  hard: { label: "Hard", mix: { easy: 0, medium: 0, hard: 1 } },
};

const JOB_STATUS_LABELS: Record<AssessmentGenerationJobStatus, string> = {
  queued: "Queued",
  running: "Running",
  succeeded: "Completed",
  partial: "Partially completed",
  failed: "Failed",
  cancelled: "Cancelled",
};

const ACTIVE_JOB_STATUSES: AssessmentGenerationJobStatus[] = [
  "queued",
  "running",
];

function questionTypeLabel(sectionType: AssessmentSection["section_type"]): string {
  if (sectionType === "technical") return "Technical MCQ";
  if (sectionType === "aptitude") return "Aptitude MCQ";
  return SECTION_TYPE_LABELS[sectionType];
}

const inputClass = `
  w-full p-3 rounded-xl border
  bg-white text-gray-900
  dark:bg-gray-800 dark:text-white
  border-gray-300 dark:border-gray-700
  outline-none focus:ring-2 focus:ring-indigo-500
`;

const labelClass =
  "block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1";

function jobStatusBadgeClass(status: AssessmentGenerationJobStatus): string {
  if (status === "succeeded") {
    return "bg-green-100 text-green-700 dark:bg-green-500/20 dark:text-green-400";
  }
  if (status === "partial") {
    return "bg-yellow-100 text-yellow-700 dark:bg-yellow-500/20 dark:text-yellow-400";
  }
  if (status === "failed" || status === "cancelled") {
    return "bg-red-100 text-red-700 dark:bg-red-500/20 dark:text-red-400";
  }
  return "bg-indigo-100 text-indigo-700 dark:bg-indigo-500/20 dark:text-indigo-400";
}

function jobStatusMessage(status: AssessmentGenerationJobStatus): string {
  if (status === "queued") {
    return "Generation is queued and will start shortly.";
  }
  if (status === "running") {
    return "Generating and validating questions. This can take a moment.";
  }
  if (status === "succeeded") {
    return "Generation completed. The new questions are drafts awaiting review.";
  }
  if (status === "partial") {
    return "Generation partially completed. Review the drafts that were created.";
  }
  if (status === "cancelled") {
    return "Generation was cancelled.";
  }
  return "Generation failed.";
}

function jobStatusIcon(status: AssessmentGenerationJobStatus) {
  if (status === "succeeded") return <CheckCircle2 size={16} />;
  if (status === "partial") return <AlertCircle size={16} />;
  if (status === "failed" || status === "cancelled") {
    return <XCircle size={16} />;
  }
  return <Clock3 size={16} />;
}

function isTerminalStatus(status: AssessmentGenerationJobStatus): boolean {
  return status !== "queued" && status !== "running";
}

function summaryNumber(
  job: AssessmentGenerationJob,
  key: string
): number | null {
  const value = job.result_summary?.[key];
  return typeof value === "number" ? value : null;
}

interface AiGenerationModalProps {
  assessmentId: number;
  section: AssessmentSection;
  onClose: () => void;
  onJobFinished: (job: AssessmentGenerationJob) => void;
}

export default function AiGenerationModal({
  assessmentId,
  section,
  onClose,
  onJobFinished,
}: AiGenerationModalProps) {
  const coding = section.section_type === "coding";
  const [hiddenCount, setHiddenCount] = useState("5");
  const [timeLimit, setTimeLimit] = useState("5");
  const [languages, setLanguages] = useState(["python", "java", "cpp"]);
  const [topicInput, setTopicInput] = useState<string>(
    coding && typeof section.settings?.requirement === "string" ? section.settings.requirement : ""
  );
  const [difficultyPreset, setDifficultyPreset] =
    useState<DifficultyPreset>("mixed");
  const [questionCount, setQuestionCount] = useState<string>(coding ? "1" : "10");
  const [marksPerQuestion, setMarksPerQuestion] = useState<string>(coding ? "10" : "1");

  const [submitting, setSubmitting] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [jobs, setJobs] = useState<AssessmentGenerationJob[]>([]);
  const [jobsLoading, setJobsLoading] = useState<boolean>(true);
  const [jobsError, setJobsError] = useState<string | null>(null);
  const [highlightedJobId, setHighlightedJobId] = useState<number | null>(null);
  const pendingJobId = useRef<number | null>(null);

  const loadJobs = useCallback(async (): Promise<AssessmentGenerationJob[]> => {
    try {
      const data = await listGenerationJobs(assessmentId, section.id);
      setJobs(data);
      setJobsError(null);
      return data;
    } catch (e) {
      setJobsError(
        e instanceof Error ? e.message : "Failed to load generation jobs"
      );
      return [];
    } finally {
      setJobsLoading(false);
    }
  }, [assessmentId, section.id]);

  useEffect(() => {
    void loadJobs();
  }, [loadJobs]);

  const hasActiveJobs = jobs.some((job) =>
    ACTIVE_JOB_STATUSES.includes(job.status)
  );

  useEffect(() => {
    if (!hasActiveJobs) return;

    const interval = window.setInterval(() => {
      void loadJobs();
    }, 3000);

    return () => window.clearInterval(interval);
  }, [hasActiveJobs, loadJobs]);

  useEffect(() => {
    const jobId = pendingJobId.current;
    if (jobId === null) return;

    const job = jobs.find((candidate) => candidate.id === jobId);
    if (!job || !isTerminalStatus(job.status)) return;

    pendingJobId.current = null;
    onJobFinished(job);
  }, [jobs, onJobFinished]);

  const handleSubmit = async (): Promise<void> => {
    if (coding && (!languages.length || !Number.isInteger(+hiddenCount) || +hiddenCount < 1 ||
        +hiddenCount > 20 || !Number.isInteger(+timeLimit) || +timeLimit < 1 || +timeLimit > 30)) {
      setError("Choose a language, 1 to 20 hidden cases and a time limit of 1 to 30 seconds.");
      return;
    }
    const count = Number(questionCount);
    if (!Number.isInteger(count) || count < 1 || count > (coding ? 3 : 20)) {
      setError(coding ? "Generate 1 to 3 problems per batch." : "Question count must be a whole number between 1 and 20.");
      return;
    }

    const marks = Number(marksPerQuestion);
    if (!Number.isInteger(marks) || marks < (coding ? 1 : 0)) {
      setError(coding ? "Use positive whole marks." : "Marks per question must be a whole number of 0 or more.");
      return;
    }

    const topics = Array.from(
      new Set(
        topicInput
          .split(",")
          .map((topic) => topic.trim())
          .filter(Boolean)
      )
    );

    setSubmitting(true);
    setError(null);

    try {
      const job = await generateQuestions(assessmentId, section.id, {
        enabled: true,
        question_count: count,
        topics,
        difficulty_mix: DIFFICULTY_PRESETS[difficultyPreset].mix,
        marks_per_question: marks,
        auto_approve: false,
        coding: coding ? { languages, hidden_case_count: +hiddenCount, time_limit_seconds: +timeLimit } : null,
      });

      setHighlightedJobId(job.id);
      if (isTerminalStatus(job.status)) {
        onJobFinished(job);
      } else {
        pendingJobId.current = job.id;
      }
      await loadJobs();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to generate questions");
      const data = await loadJobs();
      if (data.length > 0) {
        setHighlightedJobId(data[0].id);
      }
    } finally {
      setSubmitting(false);
    }
  };

  const highlightedJob =
    jobs.find((job) => job.id === highlightedJobId) ?? jobs[0] ?? null;

  return (
    <div className="fixed inset-0 bg-black/40 backdrop-blur-sm flex items-center justify-center z-50 px-4">
      <div
        className="
          bg-white dark:bg-gray-900
          w-full max-w-2xl max-h-[90vh] overflow-y-auto
          rounded-2xl p-6
          border border-gray-200 dark:border-gray-800
          shadow-xl space-y-4
        "
      >
        <div className="flex justify-between items-center">
          <div>
            <h3 className="text-gray-900 dark:text-white text-lg font-semibold">
              Generate {questionTypeLabel(section.section_type)} with AI
            </h3>
            <p className="text-xs text-gray-500 dark:text-gray-400 mt-1">
              {section.title} • {questionTypeLabel(section.section_type)}
            </p>
          </div>
          <button onClick={onClose} aria-label="Close dialog">
            <X className="text-gray-500 dark:text-gray-400 hover:text-gray-900 dark:hover:text-white" />
          </button>
        </div>

        <div className="rounded-xl border border-indigo-500/20 bg-indigo-500/10 p-3 text-xs text-indigo-700 dark:text-indigo-300">
          Generated questions are saved as drafts. Review and approve them before
          assigning candidates.
          {coding && " Generate up to three problems per batch. Docker checks each selected language against two examples and every hidden case. This can take several minutes."}
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div className="sm:col-span-2">
            <label className={labelClass} htmlFor="generation-topics">
              Topics
            </label>
            <input
              id="generation-topics"
              type="text"
              value={topicInput}
              onChange={(e) => setTopicInput(e.target.value)}
              placeholder={coding ? "e.g. arrays, binary search, stacks" : "e.g. percentages, ratios, logical reasoning"}
              className={inputClass}
            />
            <p className="mt-1 text-xs text-gray-500 dark:text-gray-400">
              Optional. Separate multiple topics with commas.
            </p>
          </div>

          <div>
            <label className={labelClass} htmlFor="generation-difficulty">
              Difficulty
            </label>
            <select
              id="generation-difficulty"
              value={difficultyPreset}
              onChange={(e) =>
                setDifficultyPreset(e.target.value as DifficultyPreset)
              }
              className={inputClass}
            >
              {(
                Object.keys(DIFFICULTY_PRESETS) as DifficultyPreset[]
              ).map((preset) => (
                <option key={preset} value={preset}>
                  {DIFFICULTY_PRESETS[preset].label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className={labelClass} htmlFor="generation-count">
              Question Count
            </label>
            <input
              id="generation-count"
              type="number"
              min={1}
              max={coding ? 3 : 20}
              step={1}
              value={questionCount}
              onChange={(e) => setQuestionCount(e.target.value)}
              className={inputClass}
            />
          </div>

          <div>
            <label className={labelClass} htmlFor="generation-marks">
              Marks per Question
            </label>
            <input
              id="generation-marks"
              type="number"
              min={coding ? 1 : 0}
              step={1}
              value={marksPerQuestion}
              onChange={(e) => setMarksPerQuestion(e.target.value)}
              className={inputClass}
            />
          </div>
        </div>

        {coding && <fieldset className="space-y-3 rounded-xl border p-4">
          <legend className={labelClass}>Coding validation</legend>
          <div className="flex flex-wrap gap-4">
            {["python","java","cpp"].map((lang,i) => <label key={lang} className="flex gap-2 items-center text-sm">
              <input type="checkbox" checked={languages.includes(lang)}
                onChange={e => setLanguages(e.target.checked ? [...languages,lang] : languages.filter(l=>l!==lang))}/>
              {["Python","Java","C++"][i]}
            </label>)}
          </div>
          <div className="grid sm:grid-cols-2 gap-3">
            <label className={labelClass}>Hidden cases
              <input className={inputClass} type="number" min={1} max={20} value={hiddenCount} onChange={e=>setHiddenCount(e.target.value)}/>
            </label>
            <label className={labelClass}>Seconds per case
              <input className={inputClass} type="number" min={1} max={30} value={timeLimit} onChange={e=>setTimeLimit(e.target.value)}/>
            </label>
          </div>
        </fieldset>}

        <button
          onClick={handleSubmit}
          disabled={submitting || (coding && hasActiveJobs)}
          className="w-full flex items-center justify-center gap-2 bg-indigo-600 hover:bg-indigo-700 text-white py-3 rounded-xl font-medium transition disabled:opacity-60"
        >
          <Sparkles size={16} />
          {coding && hasActiveJobs ? "Generating and testing solutions..." : submitting ? "Generating..." : "Generate Questions"}
        </button>

        {error && (
          <p className="text-sm text-red-600 dark:text-red-400 text-center">
            {error}
          </p>
        )}

        {highlightedJob && (
          <div className="rounded-xl border border-gray-200 dark:border-gray-800 p-4 space-y-3">
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-center gap-2">
                <span
                  className={`flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-medium ${jobStatusBadgeClass(
                    highlightedJob.status
                  )}`}
                >
                  {jobStatusIcon(highlightedJob.status)}
                  {JOB_STATUS_LABELS[highlightedJob.status]}
                </span>
                <span className="text-xs text-gray-500 dark:text-gray-400">
                  Job #{highlightedJob.id}
                </span>
              </div>
              <span className="text-xs text-gray-500 dark:text-gray-400">
                {formatDateTime(highlightedJob.created_at)}
              </span>
            </div>

            <p className="text-sm text-gray-600 dark:text-gray-400">
              {jobStatusMessage(highlightedJob.status)}
            </p>

            {highlightedJob.result_summary && (
              <div className="flex flex-wrap gap-2 text-xs">
                {[
                  ["Requested", "requested_count"],
                  ["Generated", "generated_count"],
                  ["Valid", "valid_count"],
                  ["Rejected", "rejected_count"],
                ].map(([label, key]) => {
                  const value = summaryNumber(highlightedJob, key);
                  if (value === null) return null;
                  return (
                    <span
                      key={key}
                      className="rounded-lg bg-gray-100 dark:bg-gray-800 px-2.5 py-1 text-gray-700 dark:text-gray-300"
                    >
                      {label}: {value}
                    </span>
                  );
                })}
              </div>
            )}

            {(highlightedJob.provider || highlightedJob.model) && (
              <p className="text-xs text-gray-500 dark:text-gray-400">
                Provider: {highlightedJob.provider ?? "Unknown"}
                {highlightedJob.model && ` • Model: ${highlightedJob.model}`}
              </p>
            )}

            {highlightedJob.error && (
              <div className="rounded-lg bg-red-500/10 border border-red-500/20 p-3 text-xs text-red-600 dark:text-red-400">
                {highlightedJob.error}
              </div>
            )}
          </div>
        )}

        <div className="border-t border-gray-200 dark:border-gray-800 pt-4">
          <div className="flex items-center justify-between mb-2">
            <p className="text-sm font-semibold text-gray-900 dark:text-white">
              Recent Generation Jobs
            </p>
            <button
              onClick={() => void loadJobs()}
              disabled={jobsLoading}
              aria-label="Refresh generation jobs"
              className="flex items-center gap-1 text-xs font-medium text-indigo-600 dark:text-indigo-400 hover:underline disabled:opacity-60"
            >
              <RefreshCw size={12} />
              Refresh
            </button>
          </div>

          {jobsLoading && (
            <p className="text-xs text-gray-500 dark:text-gray-400">
              Loading generation jobs...
            </p>
          )}

          {!jobsLoading && jobsError && (
            <p className="text-xs text-red-600 dark:text-red-400">
              {jobsError}
            </p>
          )}

          {!jobsLoading && !jobsError && jobs.length === 0 && (
            <p className="text-xs text-gray-500 dark:text-gray-400">
              No generation jobs yet.
            </p>
          )}

          {!jobsLoading && !jobsError && jobs.length > 0 && (
            <div className="max-h-44 overflow-y-auto space-y-1">
              {jobs.map((job) => (
                <button
                  key={job.id}
                  onClick={() => setHighlightedJobId(job.id)}
                  className={`w-full flex items-center justify-between gap-3 rounded-lg border px-3 py-2 text-left transition ${
                    highlightedJob?.id === job.id
                      ? "border-indigo-500 bg-indigo-500/5"
                      : "border-gray-200 dark:border-gray-800 hover:border-indigo-400"
                  }`}
                >
                  <div className="flex items-center gap-2 min-w-0">
                    <span
                      className={`px-2 py-0.5 rounded-full text-[11px] font-medium ${jobStatusBadgeClass(
                        job.status
                      )}`}
                    >
                      {JOB_STATUS_LABELS[job.status]}
                    </span>
                    <span className="text-xs text-gray-600 dark:text-gray-400 truncate">
                      Job #{job.id}
                      {job.error ? ` • ${job.error}` : ""}
                    </span>
                  </div>
                  <span className="shrink-0 text-[11px] text-gray-500 dark:text-gray-400">
                    {formatDateTime(job.created_at)}
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>

        <button
          onClick={onClose}
          className="w-full py-2.5 rounded-xl text-sm font-medium bg-gray-100 text-gray-700 hover:bg-gray-200 dark:bg-gray-800 dark:text-gray-300 dark:hover:bg-gray-700 transition"
        >
          Close
        </button>
      </div>
    </div>
  );
}
