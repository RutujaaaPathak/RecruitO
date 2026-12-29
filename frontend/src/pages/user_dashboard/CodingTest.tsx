import { wantedResult } from "./practice/data";
import { apiDate } from "@/lib/datetime";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { motion } from "framer-motion";
import {
  ArrowLeft,
  Braces,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Code2,
  Cpu,
  FileText,
  Lightbulb,
  ListChecks,
  Loader2,
  Play,
  RotateCcw,
  Send,
  Terminal,
  Trash2,
  Trophy,
  XCircle,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { api } from "../../lib/api";
import JobStatus from "../../components/JobStatus";
import { cancelJob, follow, sendCode, type Job } from "../../lib/execution";

interface CodingTestCaseResultOut {
  case_index: number;
  passed: boolean;
  status: string;
  stdout: string;
  stderr: string;
  time_ms: number;
}

interface CodingRunOut {
  problem_index: number;
  language: string;
  compile_error: boolean;
  compile_stderr: string;
  test_results: CodingTestCaseResultOut[];
}

interface CodingSubmissionOut {
  problem_index: number;
  language: string;
  status: string;
  passed_cases: number;
  total_cases: number;
  score: number;
  execution_time_ms: number | null;
  error_message: string | null;
  results: CodingTestCaseResultOut[];
  created_at: string;
}

interface SampleCase {
  input: string;
  expected: string;
}

interface CodingProblemOut {
  id: number;
  problem_index: number;
  title: string;
  category: string;
  difficulty: string;
  description: string;
  input_format: string;
  output_format: string;
  constraints: string;
  sample_cases: SampleCase[];
  supported_languages: string[];
  guide_views: string[];
  first_solve: "independent" | "hints" | "answer" | "unknown" | null;
  submission: CodingSubmissionOut | null;
}

type SolveSummary = Record<"independent" | "hints" | "answer" | "unsolved" | "unknown", number>;

interface CodingTestDetailOut {
  id: number;
  application_id: number;
  user_id: number;
  job_title: string | null;
  company_name: string | null;
  status: "in_progress" | "completed";
  total_problems: number;
  solved_count: number;
  solve_summary: SolveSummary;
  score: number | null;
  passed: boolean | null;
  pass_percentage: number;
  remaining_seconds: number | null;
  problems: CodingProblemOut[];
  started_at: string;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
  /** Finished by the candidate while accepted code is still being graded. */
  closed?: boolean;
  work?: Job[];
}

interface CodingTestListOut {
  id: number;
  application_id: number;
  job_title: string | null;
  company_name: string | null;
  status: "in_progress" | "completed";
  total_problems: number;
  solved_count: number;
  solve_summary: SolveSummary;
  score: number | null;
  passed: boolean | null;
  pass_percentage: number;
  started_at: string;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

interface ApplicationData {
  id: number;
  job_id: number;
  status: string;
  match_score: number | null;
  created_at: string;
  job_title: string | null;
  company_name: string | null;
}

const LANGUAGES = ["python", "java", "cpp"] as const;
type Language = (typeof LANGUAGES)[number];

const LANGUAGE_LABELS: Record<Language, string> = {
  python: "Python",
  java: "Java",
  cpp: "C++",
};

const STARTERS: Record<Language, string> = {
  python: "# Read from standard input and print only the requested output.\n",
  java: "import java.util.*;\n\npublic class Main {\n    public static void main(String[] args) {\n        Scanner in = new Scanner(System.in);\n        // Write your solution here\n    }\n}\n",
  cpp: "#include <iostream>\n#include <vector>\nusing namespace std;\n\nint main() {\n    // Write your solution here\n    return 0;\n}\n",
};

const DIFFICULTY_COLORS: Record<string, string> = {
  easy: "text-good bg-good-tint border-good/25",
  medium: "text-warn bg-warn-tint border-warn/25",
  hard: "text-bad bg-bad-tint border-bad/25",
};

function errMessage(e: unknown, fallback: string): string {
  return e instanceof Error ? e.message : fallback;
}

function formatDate(iso: string | null): string {
  if (!iso) return "—";
  return apiDate(iso).toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

function scoreColor(pct: number): string {
  if (pct >= 80) return "text-good";
  if (pct >= 60) return "text-warn";
  return "text-bad";
}

type View = "loading" | "home" | "active" | "results";

export default function CodingTest() {
  const [view, setView] = useState<View>("loading");

  const [apps, setApps] = useState<ApplicationData[]>([]);
  const [tests, setTests] = useState<CodingTestListOut[]>([]);
  const [detail, setDetail] = useState<CodingTestDetailOut | null>(null);

  const [initError, setInitError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const [startingId, setStartingId] = useState<number | null>(null);
  const [resumingId, setResumingId] = useState<number | null>(null);
  const [deletingId, setDeletingId] = useState<number | null>(null);
  const [viewingId, setViewingId] = useState<number | null>(null);

  const [activeIndex, setActiveIndex] = useState(0);
  const [codeByProblem, setCodeByProblem] = useState<Record<number, string>>({});
  const [languageByProblem, setLanguageByProblem] = useState<
    Record<number, Language>
  >({});
  const [runResult, setRunResult] = useState<CodingRunOut | null>(null);
  const [running, setRunning] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [runJob, setRunJob] = useState<Job | null>(null);
  // Submissions that are being graded, by problem id.
  const [grading, setGrading] = useState<Record<number, Job>>({});
  const stops = useRef(new Map<string, () => void>());
  const [finishing, setFinishing] = useState(false);

  const [deadline, setDeadline] = useState<number | null>(null);
  const [now, setNow] = useState(Date.now);
  const seconds = deadline === null ? null : Math.max(0, Math.ceil((deadline - now) / 1000));
  const expired = seconds === 0;

  const runningRef = useRef(false);

  const codeStorageKey = (testId: number, problemIndex: number): string =>
    `recruito.coding.${testId}.problem.${problemIndex}`;

  // -------------------------------------------------------------------------
  // Data loading
  // -------------------------------------------------------------------------

  const refreshTests = useCallback(async (): Promise<void> => {
    try {
      const data = await api.get<CodingTestListOut[]>("/coding-tests");
      setTests(data);
    } catch {
      // Best-effort refresh; the home screen still renders from last state.
    }
  }, []);

  const restoreCode = useCallback((testId: number, detail_: CodingTestDetailOut): void => {
    const start = Date.now();
    setNow(start);
    setDeadline(detail_.remaining_seconds == null ? null : start + detail_.remaining_seconds * 1000);
    const restored: Record<number, string> = {};
    const languages: Record<number, Language> = {};
    for (const p of detail_.problems) {
      const key = codeStorageKey(testId, p.problem_index);
      const lang = (localStorage.getItem(key + ".language") ?? p.submission?.language ?? "python") as Language;
      languages[p.problem_index] = LANGUAGES.includes(lang) ? lang : "python";
      const saved = localStorage.getItem(key + "." + languages[p.problem_index]) ?? localStorage.getItem(key);
      if (saved !== null) restored[p.problem_index] = saved;
    }
    setCodeByProblem(restored);
    setLanguageByProblem(languages);
  }, []);

  const stopFollowing = useCallback(() => {
    stops.current.forEach(stop => stop());
    stops.current.clear();
    setGrading({});
    setRunJob(null);
  }, []);
  useEffect(() => { const all = stops.current; return () => all.forEach(stop => stop()); }, []);

  /** Show the grading of a submission until it ends, then load what the server stored. */
  const followGrading = useCallback((testId: number, job: Job): void => {
    const problem = job.question ?? 0;
    setGrading(prev => ({ ...prev, [problem]: job }));
    if (job.finished) return;
    stops.current.get("problem" + problem)?.();
    stops.current.set("problem" + problem, follow(job.id, next => {
      if (!next.finished) { setGrading(prev => ({ ...prev, [problem]: next })); return; }
      const settle = (tries: number): void => void api.get<CodingTestDetailOut>(`/coding-tests/${testId}`).then(fresh => {
        setDetail(prev => prev && prev.id === testId ? fresh : prev);
        setGrading(prev => {
          const rest = { ...prev };
          if (next.status === "succeeded" || next.status === "cancelled") delete rest[problem]; else rest[problem] = next;
          return rest;
        });
        void refreshTests();
      }).catch(() => { if (tries) window.setTimeout(() => settle(tries - 1), 2000); });
      settle(5);
    }));
  }, [refreshTests]);

  const openTest = useCallback(async (id: number): Promise<void> => {
    const data = await api.get<CodingTestDetailOut>(`/coding-tests/${id}`);
    stopFollowing();
    setDetail(data);
    restoreCode(id, data);
    data.work?.forEach(job => followGrading(id, job));
    if (data.status === "completed" || data.closed) {
      setView("results");
    } else {
      setActiveIndex(0);
      setRunResult(null);
      setView("active");
    }
    setActionError(null);
  }, [restoreCode, stopFollowing, followGrading]);

  useEffect(() => {
    let cancelled = false;

    const init = async (): Promise<void> => {
      setInitError(null);
      try {
        const [appsData, testsData] = await Promise.all([
          api.get<ApplicationData[]>("/applications"),
          api.get<CodingTestListOut[]>("/coding-tests"),
        ]);
        if (cancelled) return;
        setApps(appsData);
        setTests(testsData);

        const wanted = wantedResult();
        if (testsData.some((t) => t.id === wanted)) {
          await openTest(wanted);
          return;
        }
        const inProgress = testsData.filter((t) => t.status === "in_progress");
        if (inProgress.length > 0) {
          await openTest(inProgress[0].id);
          return;
        }
        setView("home");
      } catch (e) {
        if (!cancelled) {
          setInitError(errMessage(e, "Failed to load coding test data"));
          setView("home");
        }
      }
    };

    void init();
    return () => {
      cancelled = true;
    };
  }, [openTest]);

  // -------------------------------------------------------------------------
  // Actions
  // -------------------------------------------------------------------------

  const startTest = async (appId: number): Promise<void> => {
    setStartingId(appId);
    setActionError(null);
    try {
      const data = await api.post<CodingTestDetailOut>("/coding-tests", {
        application_id: appId,
      });
      setDetail(data);
      restoreCode(data.id, data);
      setCodeByProblem({});
      setLanguageByProblem({});
      setActiveIndex(0);
      setRunResult(null);
      setTests((prev) => [listOutFromDetail(data), ...prev]);
      setView("active");
    } catch (e) {
      setActionError(errMessage(e, "Failed to start the coding test"));
      await refreshTests();
    } finally {
      setStartingId(null);
    }
  };

  const resumeTest = async (id: number): Promise<void> => {
    setResumingId(id);
    setActionError(null);
    try {
      await openTest(id);
    } catch (e) {
      setActionError(errMessage(e, "Failed to resume the coding test"));
    } finally {
      setResumingId(null);
    }
  };

  const viewResult = async (t: CodingTestListOut): Promise<void> => {
    setViewingId(t.id);
    setActionError(null);
    try {
      const data = await api.get<CodingTestDetailOut>(`/coding-tests/${t.id}`);
      stopFollowing();
      setDetail(data);
      data.work?.forEach(job => followGrading(t.id, job));
      setView("results");
    } catch (e) {
      setActionError(errMessage(e, "Failed to load the results"));
    } finally {
      setViewingId(null);
    }
  };

  const deleteTest = async (t: CodingTestListOut): Promise<void> => {
    setDeletingId(t.id);
    setActionError(null);
    try {
      await api.del<void>(`/coding-tests/${t.id}`);
      setTests((prev) => prev.filter((x) => x.id !== t.id));
    } catch (e) {
      setActionError(errMessage(e, "Failed to delete the coding test"));
    } finally {
      setDeletingId(null);
    }
  };

  const backToHome = async (): Promise<void> => {
    stopFollowing();
    setView("home");
    setDetail(null);
    setRunResult(null);
    setActionError(null);
    await refreshTests();
  };

  const setCode = (index: number, value: string): void => {
    setCodeByProblem((prev) => ({ ...prev, [index]: value }));
    if (detail) {
      const key = codeStorageKey(detail.id, index);
      localStorage.setItem(key + "." + activeLanguage, value);
      localStorage.setItem(key + ".language", activeLanguage);
      setRunResult(null);
    }
  };

  const activeProblem = detail?.problems[activeIndex] ?? null;
  const activeLanguage = activeProblem
    ? languageByProblem[activeProblem.problem_index] ?? "python"
    : "python";

  const activeCode = activeProblem
    ? codeByProblem[activeProblem.problem_index] ?? STARTERS[activeLanguage]
    : "";

  useEffect(() => {
    if (deadline === null || view !== "active") return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [deadline, view]);

  useEffect(() => {
    if (!expired || view !== "active" || !detail || running || submitting || finishing) return;
    let cancelled = false;
    const check = async () => {
      try {
        const result = await api.get<CodingTestDetailOut>("/coding-tests/" + detail.id);
        if (cancelled) return;
        if (result.status === "completed" || result.closed) {
          setDetail(result);
          result.work?.forEach(job => followGrading(result.id, job));
          setView("results");
          await refreshTests();
        } else if (result.remaining_seconds) {
          setDeadline(Date.now() + result.remaining_seconds * 1000);
        }
      } catch (e) {
        if (!cancelled) setActionError(errMessage(e, "Could not load results. Retry Finish Test."));
      }
    };
    void check();
    return () => { cancelled = true; };
  }, [expired, view, detail, running, submitting, finishing, refreshTests, followGrading]);

  const runSample = async (): Promise<void> => {
    if (!detail || !activeProblem || runningRef.current || expired) return;
    runningRef.current = true;
    setRunning(true);
    setRunResult(null);
    setActionError(null);
    try {
      const about = { problem_index: activeProblem.problem_index, language: activeLanguage };
      const { job, result } = await sendCode<CodingRunOut>(`/coding-tests/${detail.id}/run`, {
        ...about,
        code: activeCode.length > 0 ? activeCode : " ",
      });
      if (result) setRunResult(result);
      if (job) {
        setRunJob(job);
        const last = await new Promise<Job>(done => {
          stops.current.get("run")?.();
          const stop = follow(job.id, next => { setRunJob(next); if (next.finished) done(next); });
          stops.current.set("run", () => { stop(); done({ ...job, status: "cancelled", finished: true }); });
        });
        setRunJob(null);
        if (last.status === "succeeded") setRunResult({ ...about, ...(last.result as Omit<CodingRunOut, keyof typeof about>) });
        else if (last.status !== "cancelled") setActionError(last.message);
      }
    } catch (e) {
      setActionError(errMessage(e, "Failed to run your code"));
    } finally {
      runningRef.current = false;
      setRunning(false);
    }
  };

  const submitSolution = async (): Promise<void> => {
    if (!detail || !activeProblem || runningRef.current || expired) return;
    if (
      !window.confirm(
        "Submit this solution for grading against the hidden test cases?"
      )
    ) {
      return;
    }
    runningRef.current = true;
    setSubmitting(true);
    setRunResult(null);
    setActionError(null);
    try {
      const { job, result: res } = await sendCode<CodingSubmissionOut>(
        `/coding-tests/${detail.id}/submit`,
        {
          problem_index: activeProblem.problem_index,
          language: activeLanguage,
          code: activeCode.length > 0 ? activeCode : " ",
        },
        !!detail.work
      );
      if (job) {
        followGrading(detail.id, { ...job, question: job.question ?? activeProblem.id });
        return;
      }
      if (!res) return;
      setDetail((prev) => {
        if (!prev) return prev;
        return {
          ...prev,
          problems: prev.problems.map((p) =>
            p.problem_index === res.problem_index
              ? { ...p, submission: res }
              : p
          ),
        };
      });
      await refreshTests();
    } catch (e) {
      setActionError(errMessage(e, "Failed to submit your solution"));
    } finally {
      runningRef.current = false;
      setSubmitting(false);
    }
  };

  function recordViews(problemId: number, views: string[]) {
    setDetail(current => current && ({
      ...current,
      problems: current.problems.map(problem => problem.id === problemId
        ? { ...problem, guide_views: [...new Set([...problem.guide_views, ...views])] }
        : problem),
    }));
  }

  const finishTest = async (): Promise<void> => {
    if (!detail) return;
    if (
      !window.confirm(
        "Finish this coding test? You can no longer run or submit code after finishing."
      )
    ) {
      return;
    }
    setFinishing(true);
    setActionError(null);
    try {
      const data = await api.post<CodingTestDetailOut>(
        `/coding-tests/${detail.id}/finish`
      );
      setDetail(data);
      data.work?.forEach(job => followGrading(data.id, job));
      await refreshTests();
      setView("results");
    } catch (e) {
      setActionError(errMessage(e, "Failed to finish the coding test"));
    } finally {
      setFinishing(false);
    }
  };

  // -------------------------------------------------------------------------
  // Derived state
  // -------------------------------------------------------------------------

  const inProgressByApp = useMemo(() => {
    const map: Record<number, CodingTestListOut> = {};
    tests.forEach((t) => {
      if (t.status === "in_progress" && !map[t.application_id]) {
        map[t.application_id] = t;
      }
    });
    return map;
  }, [tests]);

  const inProgressTests = useMemo(
    () => tests.filter((t) => t.status === "in_progress"),
    [tests]
  );

  const completedTests = useMemo(
    () => tests.filter((t) => t.status === "completed"),
    [tests]
  );

  const solvedCount = useMemo(
    () =>
      detail
        ? detail.problems.filter(
            (p) => p.submission?.status === "passed"
          ).length
        : 0,
    [detail]
  );

  // -------------------------------------------------------------------------
  // Render helpers
  // -------------------------------------------------------------------------

  const ErrorBanner = ({ message }: { message: string }) => (
    <div className="p-4 rounded-lg bg-bad-tint border border-bad/25 text-bad text-sm">
      {message}
    </div>
  );

  const backButton = (label: string) => (
    <button
      onClick={() => void backToHome()}
      disabled={running || submitting || finishing}
      className="flex items-center gap-2 text-faint hover:text-ink text-sm transition"
    >
      <ArrowLeft size={16} /> {label}
    </button>
  );

  const DifficultyBadge = ({ difficulty }: { difficulty: string }) => (
    <span
      className={`text-xs px-2.5 py-1 rounded-full border capitalize ${
        DIFFICULTY_COLORS[difficulty] ?? "bg-sunken border-line text-soft"
      }`}
    >
      {difficulty === "easy" ? "Beginner" : difficulty === "medium" ? "Intermediate" : "Advanced"}
    </span>
  );

  const statusIcon = (status: string | null | undefined) => {
    if (status === "passed") {
      return <CheckCircle2 size={16} className="text-good" />;
    }
    if (status === "failed" || status === "error") {
      return <XCircle size={16} className="text-bad" />;
    }
    return (
      <span className="w-4 h-4 rounded-full border-2 border-line-strong" />
    );
  };

  // -------------------------------------------------------------------------
  // Screens
  // -------------------------------------------------------------------------

  const renderHome = () => (
    <div className="space-y-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl tracking-[-0.02em] font-semibold flex items-center gap-3">
            <Code2 size={24} className="text-brand-ink" />
            Coding Test
          </h1>
          <p className="text-faint mt-2">
            Solve programming challenges in Python, Java or C++. Your score is
            based on the hidden test cases your solution passes. Each attempt draws from 30 problems
            across beginner, intermediate and advanced levels. You have 15 minutes per problem,
            shared across the test. Only submitted solutions count.
          </p>
        </div>
      </div>

      {initError && <ErrorBanner message={initError} />}
      {actionError && <ErrorBanner message={actionError} />}

      {inProgressTests.length > 0 && (
        <div className="p-6 rounded-xl bg-surface border border-line shadow-panel">
          <h2 className="text-lg font-semibold mb-4 flex items-center gap-2">
            <Clock size={18} className="text-brand-ink" /> In progress
          </h2>
          <div className="space-y-3">
            {inProgressTests.map((t) => (
              <div
                key={t.id}
                className="p-5 rounded-xl bg-surface border border-line flex flex-wrap items-center justify-between gap-4"
              >
                <div>
                  <p className="font-semibold">{t.job_title || "Role"}</p>
                  <p className="text-faint text-sm">
                    {t.company_name || "Company"}
                  </p>
                  <p className="text-faint text-xs mt-1">
                    {t.solved_count} of {t.total_problems} solved • started{" "}
                    {formatDate(t.started_at)}
                  </p>
                </div>
                <Button
                  onClick={() => void resumeTest(t.id)}
                  disabled={resumingId === t.id}
                  className="bg-brand hover:bg-brand-hover text-on-brand"
                >
                  {resumingId === t.id ? (
                    <Loader2 size={16} className="animate-spin" />
                  ) : (
                    <Play size={16} />
                  )}
                  Resume
                </Button>
              </div>
            ))}
          </div>
        </div>
      )}

      <div>
        <h2 className="text-lg font-semibold mb-4">Pick an application</h2>
        {apps.length === 0 ? (
          <p className="text-faint">
            You don't have any applications yet. Apply to a job first so you
            can take a coding test for it.
          </p>
        ) : (
          <div className="grid md:grid-cols-2 xl:grid-cols-3 gap-5">
            {apps.map((app, index) => {
              const inProgress = inProgressByApp[app.id];
              const isStarting = startingId === app.id;
              return (
                <motion.div
                  key={app.id}
                  initial={{ opacity: 0, y: 20 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ delay: index * 0.05 }}
                  className="p-6 rounded-xl bg-surface border border-line hover:bg-sunken transition flex flex-col gap-3"
                >
                  <div>
                    <h3 className="text-lg font-semibold">
                      {app.job_title || "Role"}
                    </h3>
                    <p className="text-soft text-sm">
                      {app.company_name || "Company"}
                    </p>
                    <p className="text-faint text-xs mt-1">
                      Applied {formatDate(app.created_at)}
                      {app.match_score != null
                        ? ` • ATS ${app.match_score}%`
                        : ""}
                    </p>
                  </div>
                  {inProgress ? (
                    <div className="flex items-center justify-between mt-auto">
                      <span className="text-xs text-brand-ink flex items-center gap-1.5">
                        <Clock size={12} /> In progress
                      </span>
                      <Button
                        size="sm"
                        onClick={() => void resumeTest(inProgress.id)}
                        disabled={resumingId === inProgress.id}
                        className="bg-brand hover:bg-brand-hover text-on-brand"
                      >
                        {resumingId === inProgress.id ? (
                          <Loader2 size={14} className="animate-spin" />
                        ) : (
                          <Play size={14} />
                        )}
                        Resume
                      </Button>
                    </div>
                  ) : (
                    <Button
                      size="sm"
                      onClick={() => void startTest(app.id)}
                      disabled={isStarting}
                      className="bg-brand hover:bg-brand-hover text-on-brand mt-auto"
                    >
                      {isStarting ? (
                        <Loader2 size={14} className="animate-spin" />
                      ) : (
                        <Play size={14} />
                      )}
                      Start Coding Test
                    </Button>
                  )}
                </motion.div>
              );
            })}
          </div>
        )}
      </div>

      <div>
        <h2 className="text-lg font-semibold mb-4">Previous attempts</h2>
        {completedTests.length === 0 ? (
          <p className="text-faint">
            No completed coding tests yet. Your results will appear here.
          </p>
        ) : (
          <div className="space-y-3">
            {completedTests.map((t) => (
              <motion.div
                key={t.id}
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                className="p-5 rounded-xl bg-surface border border-line flex flex-wrap items-center justify-between gap-4"
              >
                <div>
                  <p className="font-semibold">
                    {t.job_title || "Role"}
                    <span className="ml-2 text-faint text-sm font-normal">
                      {t.company_name || "Company"}
                    </span>
                  </p>
                  <p className="text-faint text-xs mt-1">
                    {t.total_problems} problems • completed{" "}
                    {formatDate(t.completed_at)}
                  </p>
                </div>
                <div className="flex items-center gap-3">
                  {t.score != null && (
                    <div className="text-right">
                      <span
                        className={`text-xl font-bold ${scoreColor(t.score)}`}
                      >
                        {t.score}%
                      </span>
                      <span className="block text-xs text-faint">
                        {t.passed ? "Passed" : "Failed"}
                      </span>
                    </div>
                  )}
                  <Button
                    size="sm"
                    onClick={() => void viewResult(t)}
                    disabled={viewingId === t.id}
                    className="border border-line-strong bg-surface text-ink hover:bg-sunken"
                  >
                    {viewingId === t.id ? (
                      <Loader2 size={14} className="animate-spin" />
                    ) : (
                      <FileText size={14} />
                    )}
                    View Results
                  </Button>
                  <button
                    onClick={() => void deleteTest(t)}
                    disabled={deletingId === t.id}
                    title="Delete coding test"
                    className="text-faint hover:text-bad transition disabled:opacity-50"
                  >
                    {deletingId === t.id ? (
                      <Loader2 size={15} className="animate-spin" />
                    ) : (
                      <Trash2 size={15} />
                    )}
                  </button>
                </div>
                <SolveBreakdown counts={t.solve_summary} compact />
              </motion.div>
            ))}
          </div>
        )}
      </div>
    </div>
  );

  const renderActive = () => {
    if (!detail || !activeProblem) {
      return (
        <div className="space-y-8">
          <h1 className="text-2xl tracking-[-0.02em] font-semibold">Coding Test</h1>
          <ErrorBanner message="Could not load the current coding test." />
        </div>
      );
    }

    const problem = activeProblem;
    const runResults = runResult?.test_results ?? [];

    return (
      <div className="space-y-8">
        <div className="flex flex-wrap items-center justify-between gap-4">
          {backButton("Back")}
          {seconds !== null && (
            <span role="timer" className={"flex items-center gap-2 font-mono tabular-nums " + (seconds < 300 ? "text-bad" : "text-good")}>
              <Clock size={16} />
              {expired ? "Time is up" : Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0") + " remaining"}
            </span>
          )}
          <Button
            onClick={() => void finishTest()}
            disabled={finishing || running || submitting}
            className="bg-brand hover:bg-brand-hover text-on-brand"
          >
            {finishing ? (
              <Loader2 size={16} className="animate-spin" />
            ) : (
              <Send size={15} />
            )}
            Finish Test
          </Button>
        </div>

        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <h1 className="text-2xl tracking-[-0.02em] font-semibold">
              {detail.job_title || "Role"}
            </h1>
            <p className="text-faint mt-1">
              {detail.company_name || "Company"} • {detail.total_problems}{" "}
              problems {seconds === null ? "(untimed)" : ""}
            </p>
          </div>
          <span className="text-sm text-soft">
            Solved{" "}
            <span className="text-ink font-semibold">
              {solvedCount}
            </span>{" "}
            of {detail.total_problems}
          </span>
        </div>

        {actionError && <ErrorBanner message={actionError} />}

        {/* Problem selector */}
        <div className="flex flex-wrap gap-2">
          {detail.problems.map((p, index) => {
            const isActive = index === activeIndex;
            const sub = p.submission;
            return (
              <button
                key={p.id}
                disabled={running || submitting || finishing}
                type="button"
                onClick={() => {
                  setActiveIndex(index);
                  setRunResult(null);
                  setActionError(null);
                }}
                className={`flex items-center gap-2 px-4 py-2.5 rounded-lg border text-sm transition ${
                  isActive
                    ? "bg-brand-tint border-brand/30 text-ink"
                    : "bg-surface border-line text-soft hover:bg-sunken"
                }`}
              >
                {statusIcon(sub?.status ?? null)}
                <span>
                  {index + 1}. {p.title}
                </span>
                {sub && (
                  <span className="text-xs text-faint">
                    {sub.score}%
                  </span>
                )}
              </button>
            );
          })}
        </div>

        {/* Problem statement */}
        <motion.div
          key={problem.problem_index}
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          className="p-6 rounded-xl bg-surface border border-line"
        >
          <div className="flex flex-wrap items-center gap-2 mb-3">
            <span className="text-xs px-2.5 py-1 rounded-full bg-brand-tint text-brand-ink">
              {problem.category.replace(/_/g, " ")}
            </span>
            <DifficultyBadge difficulty={problem.difficulty} />
            {problem.submission && (
              <span
                className={`text-xs px-2.5 py-1 rounded-full ${
                  problem.submission.status === "passed"
                    ? "bg-good-tint text-good"
                    : "bg-bad-tint text-bad"
                }`}
              >
                {problem.submission.status === "passed"
                  ? "Solved"
                  : problem.submission.status === "error"
                  ? "Error"
                  : "Attempted"}
              </span>
            )}
          </div>

          <h2 className="text-lg font-semibold flex items-center gap-3 mb-4">
            <Braces size={22} className="text-brand-ink" />
            {problem.title}
          </h2>

          <p className="text-ink leading-relaxed whitespace-pre-wrap mb-5">
            {problem.description}
          </p>

          <div className="grid md:grid-cols-2 gap-4 mb-5">
            <div className="p-4 rounded-lg bg-sunken border border-line">
              <h3 className="text-xs text-brand-ink mb-1.5 flex items-center gap-1.5">
                <Terminal size={13} /> Input format
              </h3>
              <p className="text-soft text-sm whitespace-pre-wrap">
                {problem.input_format}
              </p>
            </div>
            <div className="p-4 rounded-lg bg-sunken border border-line">
              <h3 className="text-xs text-brand-ink mb-1.5 flex items-center gap-1.5">
                <ListChecks size={13} /> Output format
              </h3>
              <p className="text-soft text-sm whitespace-pre-wrap">
                {problem.output_format}
              </p>
            </div>
          </div>

          <div className="p-4 rounded-lg bg-warn-tint border border-warn/25 mb-5">
            <h3 className="text-xs text-warn mb-1.5 flex items-center gap-1.5">
              <Lightbulb size={13} /> Constraints
            </h3>
            <p className="text-soft text-sm whitespace-pre-wrap">
              {problem.constraints}
            </p>
          </div>

          <h3 className="text-sm font-semibold mb-2 text-ink">
            Sample test cases
          </h3>
          <div className="space-y-3">
            {problem.sample_cases.map((sc, i) => (
              <div
                key={i}
                className="grid md:grid-cols-2 gap-3 p-4 rounded-lg bg-sunken border border-line"
              >
                <div>
                  <p className="text-xs text-faint mb-1">
                    Sample input
                  </p>
                  <pre className="bg-sunken rounded-lg p-3 text-ink text-xs font-mono overflow-x-auto whitespace-pre-wrap">
                    {sc.input}
                  </pre>
                </div>
                <div>
                  <p className="text-xs text-faint mb-1">
                    Expected output
                  </p>
                  <pre className="bg-sunken rounded-lg p-3 text-ink text-xs font-mono overflow-x-auto whitespace-pre-wrap">
                    {sc.expected}
                  </pre>
                </div>
              </div>
            ))}
          </div>
          <ProblemGuide key={problem.id + activeLanguage} testId={detail.id} problem={problem} onViews={recordViews} language={activeLanguage} />
        </motion.div>

        {/* Editor */}
        <div className="p-6 rounded-xl bg-surface border border-line">
          <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
            <h2 className="text-lg font-semibold flex items-center gap-2">
              <Cpu size={18} className="text-brand-ink" /> Your solution
            </h2>
            <div className="flex items-center gap-2">
              <label className="text-xs text-faint">Language</label>
              <select
                value={activeLanguage}
                onChange={(e) => {
                  const lang = e.target.value as Language;
                  if (!LANGUAGES.includes(lang)) return;
                  const index = problem.problem_index;
                  const key = codeStorageKey(detail.id, index);
                  localStorage.setItem(key + "." + activeLanguage, activeCode);
                  localStorage.setItem(key + ".language", lang);
                  const draft = localStorage.getItem(key + "." + lang) ?? STARTERS[lang];
                  setCodeByProblem((prev) => ({ ...prev, [index]: draft }));
                  setRunResult(null);
                  setLanguageByProblem((prev) => ({
                    ...prev,
                    [problem.problem_index]: lang,
                  }));
                }}
                disabled={running || submitting || finishing || expired}
                className="bg-sunken border border-line-strong text-ink text-sm rounded-lg px-3 py-2 focus:outline-none focus:ring-2 focus:ring-brand/40"
              >
                {LANGUAGES.map((lang) => (
                  <option key={lang} value={lang} className="bg-surface">
                    {LANGUAGE_LABELS[lang]}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <textarea
            aria-label="Solution editor"
            onKeyDown={(event) => {
              if (event.key !== "Tab" || event.shiftKey) return;
              event.preventDefault();
              const editor = event.currentTarget;
              editor.setRangeText("    ", editor.selectionStart, editor.selectionEnd, "end");
              setCode(problem.problem_index, editor.value);
            }}
            value={activeCode}
            onChange={(e) => setCode(problem.problem_index, e.target.value)}
            disabled={running || submitting || finishing || expired}
            spellCheck={false}
            placeholder={`Write your ${LANGUAGE_LABELS[activeLanguage]} solution here. Read the input from stdin and write the answer to stdout.`}
            className="w-full h-72 rounded-lg bg-sunken border border-line p-4 font-mono text-sm text-ink focus:outline-none focus:ring-2 focus:ring-brand/40 disabled:opacity-60 resize-y"
          />

          <div className="flex flex-wrap items-center gap-3 mt-4">
            <Button
              onClick={() => void runSample()}
              disabled={running || submitting || finishing || expired || !activeCode.trim()}
              className="border border-line-strong bg-surface text-ink hover:bg-sunken"
            >
              {running ? (
                <Loader2 size={16} className="animate-spin" />
              ) : (
                <Play size={16} />
              )}
              Run Sample Cases
            </Button>
            <Button
              onClick={() => void submitSolution()}
              disabled={running || submitting || finishing || expired || !activeCode.trim()}
              className="bg-brand hover:bg-brand-hover text-on-brand"
            >
              {submitting ? (
                <Loader2 size={16} className="animate-spin" />
              ) : (
                <Send size={15} />
              )}
              Submit Solution
            </Button>
            {problem.submission && (
              <span className="text-xs text-faint ml-auto">
                Last graded:{" "}
                <span className="text-ink">
                  {problem.submission.passed_cases}/{problem.submission.total_cases}{" "}
                  hidden cases • score{" "}
                  <span className={scoreColor(problem.submission.score)}>
                    {problem.submission.score}%
                  </span>
                </span>
              </span>
            )}
          </div>

          {runJob && <JobStatus job={runJob} onCancel={() => void cancelJob(runJob.id).catch(() => undefined)} />}
          {grading[problem.id] && <JobStatus job={grading[problem.id]} />}

          <div role="status" className="mt-3 text-sm text-soft">
            {runJob ? null : running ? "Running sample cases..." : submitting ? "Grading hidden cases..." : finishing ? "Finalizing results..." : null}
            {!running && !submitting && !runResult && !grading[problem.id] && problem.submission && (
              <>
                <p>Last submission ({problem.submission.language}) &middot; {problem.submission.results.map((r) => r.status.replace(/_/g, " ")).join(" / ")}</p>
                {problem.submission.error_message && <pre className="whitespace-pre-wrap text-bad">{problem.submission.error_message}</pre>}
              </>
            )}
          </div>

          {runResult && (
            <div className="mt-6">
              <div className="flex flex-wrap items-center gap-3 mb-3">
                <h3 className="text-sm font-semibold text-ink">
                  Sample-case run results
                </h3>
                {runResult.compile_error ? (
                  <span className="text-xs px-2.5 py-1 rounded-full bg-bad-tint text-bad">
                    Compilation failed
                  </span>
                ) : (
                  <span className="text-xs px-2.5 py-1 rounded-full bg-good-tint text-good">
                    {runResults.filter((r) => r.passed).length} / {runResults.length} samples passed
                  </span>
                )}
              </div>

              {runResult.compile_error && runResult.compile_stderr ? (
                <pre className="bg-sunken rounded-lg p-3 text-bad text-xs font-mono overflow-x-auto whitespace-pre-wrap mb-3">
                  {runResult.compile_stderr}
                </pre>
              ) : null}

              <div className="space-y-3">
                {runResults.map((r) => (
                  <div
                    key={r.case_index}
                    className={`p-4 rounded-lg border ${
                      r.passed
                        ? "bg-good-tint border-good/25"
                        : "bg-bad-tint border-bad/25"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                      <span className="flex items-center gap-2 text-sm font-medium">
                        {r.passed ? (
                          <CheckCircle2 size={15} className="text-good" />
                        ) : (
                          <XCircle size={15} className="text-bad" />
                        )}
                        Sample case {r.case_index + 1}
                      </span>
                      <span className="text-xs text-faint">
                        {r.status.replace(/_/g, " ")} • {r.time_ms} ms
                      </span>
                    </div>
                    {r.stdout ? (
                      <pre className="bg-sunken rounded-lg p-3 text-ink text-xs font-mono overflow-x-auto whitespace-pre-wrap">
                        {r.stdout}
                      </pre>
                    ) : null}
                    {!r.passed ? (
                      <pre className="bg-sunken rounded-lg p-3 text-bad text-xs font-mono overflow-x-auto whitespace-pre-wrap">
                        {r.stderr || "Wrong answer"}
                      </pre>
                    ) : null}
                  </div>
                ))}
              </div>

              {runResults.length === 0 && (
                <p className="text-faint text-sm">
                  No sample cases produced output.
                </p>
              )}
            </div>
          )}
        </div>

        {/* Navigation between problems */}
        <div className="flex flex-wrap items-center justify-between gap-4">
          <Button
            variant="outline"
            onClick={() => {
              setActiveIndex((idx) => Math.max(0, idx - 1));
              setRunResult(null);
              setActionError(null);
            }}
            disabled={activeIndex === 0 || running || submitting}
            className="border-line-strong text-soft hover:bg-sunken"
          >
            <ChevronLeft size={16} /> Previous Problem
          </Button>

          <div className="text-sm text-faint">
            Problem {activeIndex + 1} of {detail.problems.length}
          </div>

          <Button
            onClick={() => {
              setActiveIndex((idx) =>
                Math.min(detail.problems.length - 1, idx + 1)
              );
              setRunResult(null);
              setActionError(null);
            }}
            disabled={activeIndex === detail.problems.length - 1 || running || submitting}
            className="border border-line-strong bg-surface text-ink hover:bg-sunken"
          >
            Next Problem <ChevronRight size={16} />
          </Button>
        </div>
      </div>
    );
  };

  const renderResults = () => {
    const score = detail?.score ?? null;

    return (
      <div className="space-y-8">
        <div className="flex flex-wrap items-center justify-between gap-4">
          {backButton("Back")}
          <Button
            onClick={() => void backToHome()}
            className="bg-brand hover:bg-brand-hover text-on-brand"
          >
            <RotateCcw size={16} /> Take Another Test
          </Button>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl tracking-[-0.02em] font-semibold flex items-center gap-3">
              <Trophy size={24} className="text-warn" /> Coding Test Result
            </h1>
            <p className="text-faint mt-2">
              {detail?.job_title || "Role"} · {detail?.company_name || "Company"}
            </p>
          </div>
          {score != null && detail && (
            <div className="text-right">
              <span className="text-faint text-sm block">
                {detail.solved_count} of {detail.total_problems} problems passed on the latest submission
              </span>
              <span
                className={`text-4xl font-bold ${scoreColor(score)}`}
              >
                {score}%
              </span>
              <span
                className={`block mt-1 text-xs px-3 py-1 rounded-full inline-flex items-center gap-1.5 ${
                  detail.passed
                    ? "bg-good-tint text-good"
                    : "bg-bad-tint text-bad"
                }`}
              >
                {detail.passed ? (
                  <CheckCircle2 size={13} />
                ) : (
                  <XCircle size={13} />
                )}
                {detail.passed ? "Passed" : "Failed"} ·{" "}
                {detail.pass_percentage}% to pass
              </span>
            </div>
          )}
        </div>

        {!detail ? (
          <ErrorBanner message="The results are not available yet." />
        ) : (
          <motion.div
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            className="space-y-6"
          >
            {detail.closed && <div role="status" className="p-4 rounded-lg bg-brand-tint border border-brand/30 text-brand-ink text-sm flex items-center gap-3">
              <Loader2 size={16} className="shrink-0 animate-spin motion-reduce:animate-none" aria-hidden />
              <span>Your last {Object.keys(grading).length === 1 ? "submission is" : "submissions are"} still being graded. The result appears here when that is done. You can leave this page.</span>
            </div>}
            {Object.values(grading).some(job => job.finished) && <div role="status" className="p-4 rounded-lg bg-warn-tint border border-warn/25 text-warn text-sm">
              A system fault stopped the grading of a submission. That problem is left out of your score.
            </div>}
            <SolveBreakdown counts={detail.solve_summary} />
            <div className="p-4 rounded-lg bg-sunken border border-line text-soft text-sm">
              Your score is based on the hidden test cases each solution
              passed. Inputs and expected outputs of hidden cases are never
              shown.
            </div>

            <div className="space-y-3">
              <p className="text-sm text-soft">
                Each label reflects help used before the first passing submission.
                Later review counts toward total views without changing that label.
                Scores use the latest submission.
              </p>
              {detail.problems.map((p, index) => (
                <div
                  key={p.id}
                  className="p-5 rounded-xl bg-surface border border-line flex flex-wrap items-center justify-between gap-4"
                >
                  <div className="flex items-center gap-3">
                    {statusIcon(p.submission?.status ?? null)}
                    <div>
                      <p className="font-semibold">
                        {index + 1}. {p.title}
                      </p>
                      <p className="text-sm text-brand-ink my-1">
                        {p.first_solve ? solveLabels[p.first_solve] : "Unsolved"}
                      </p>
                      <div className="flex items-center gap-2 mt-0.5">
                        <DifficultyBadge difficulty={p.difficulty} />
                        <span className="text-xs px-2.5 py-1 rounded-full bg-brand-tint text-brand-ink">
                          {p.category.replace(/_/g, " ")}
                        </span>
                      </div>
                    </div>
                  </div>
                  {p.submission ? (
                    <div className="text-right">
                      <span className="text-xl font-bold">
                        {p.submission.score}%
                      </span>
                      <span className="block text-xs text-faint">
                        {p.submission.passed_cases}/{p.submission.total_cases}{" "}
                        hidden cases passed
                      </span>
                    </div>
                  ) : (
                    <span className="text-xs text-faint">
                      Not attempted
                    </span>
                  )}
                  <ProblemGuide key={p.id} testId={detail.id} problem={p} onViews={recordViews} />
                </div>
              ))}
            </div>

            <div className="flex flex-wrap justify-end">
              <Button
                onClick={() => void backToHome()}
                className="bg-brand hover:bg-brand-hover text-on-brand"
              >
                <RotateCcw size={16} /> Take Another Test
              </Button>
            </div>
          </motion.div>
        )}
      </div>
    );
  };

  // -------------------------------------------------------------------------
  // Render switch
  // -------------------------------------------------------------------------

  if (view === "loading") {
    return (
      <div className="flex items-center gap-3 text-soft py-16">
        <Loader2 size={20} className="animate-spin" />
        Loading your coding tests...
      </div>
    );
  }

  switch (view) {
    case "active":
      return renderActive();
    case "results":
      return renderResults();
    case "home":
    default:
      return renderHome();
  }
}

function listOutFromDetail(detail: CodingTestDetailOut): CodingTestListOut {
  return {
    id: detail.id,
    application_id: detail.application_id,
    job_title: detail.job_title,
    company_name: detail.company_name,
    status: detail.status,
    total_problems: detail.total_problems,
    solved_count: detail.solved_count,
    solve_summary: detail.solve_summary,
    score: detail.score,
    passed: detail.passed,
    pass_percentage: detail.pass_percentage,
    started_at: detail.started_at,
    completed_at: detail.completed_at,
    created_at: detail.created_at,
    updated_at: detail.updated_at,
  };
}
type Reference = { code: string; approach: string; time: string; space: string };


const solveLabels = {
  independent: "Solved independently",
  hints: "Solved with hints",
  answer: "Solved after viewing the answer",
  unknown: "Solved - help history unavailable",
};

function ProblemGuide({ testId, problem, language, onViews }: {
  testId: number;
  problem: CodingProblemOut;
  language?: Language;
  onViews: (problemId: number, views: string[]) => void;
}) {
  const endpoint = `/coding-tests/${testId}/problems/${problem.problem_index}/guide/`;
  const viewed = new Set(problem.guide_views);
  const [hints, setHints] = useState<string[]>([]);
  const [answer, setAnswer] = useState<Reference | null>(null);
  const [selected, setSelected] = useState<Language>(language ?? "python");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function reveal(item: string) {
    setBusy(true);
    setError("");
    try {
      const data = await api.post<({ hint: string } | Reference) & { views: string[] }>(endpoint + item);
      onViews(problem.id, data.views);
      if ("hint" in data) setHints(previous => [...previous, data.hint]);
      else setAnswer(data);
    } catch (e) {
      setError(errMessage(e, "Could not load help. Please try again."));
    } finally { setBusy(false); }
  }

  const button = "rounded-lg px-3 py-2 text-sm font-medium disabled:opacity-50";
  const seen = LANGUAGES.filter(lang => viewed.has(lang)).map(lang => LANGUAGE_LABELS[lang]);
  return <section aria-label="Practice help" className="w-full min-w-0 mt-4 space-y-3">
    <div className="flex flex-wrap gap-2 items-center">
      <button type="button" disabled={busy}
        className={button + " bg-warn-tint text-warn hover:bg-warn-tint flex items-center gap-2"}
        onClick={() => hints.length === 2 ? setHints([]) : void reveal("hint" + (hints.length + 1))}>
        <Lightbulb size={16} />{["Get Hint", "Get Next Hint", "Hide Hints"][hints.length]}
      </button>
      <button type="button" disabled={busy} className={button + " bg-brand-tint text-brand-ink hover:bg-brand-tint"}
        onClick={() => answer ? setAnswer(null) : void reveal(selected)}>
        {answer ? "Hide Answer" : "Show Answer"}
      </button>
      <select aria-label="Answer language" value={selected} disabled={busy}
        className="bg-surface rounded-lg px-2 py-2 text-sm"
        onChange={event => { setSelected(event.target.value as Language); setAnswer(null); }}>
        {LANGUAGES.map(lang => <option key={lang} value={lang}>{LANGUAGE_LABELS[lang]}</option>)}
      </select>
      {busy && <span role="status">Loading...</span>}
    </div>
    {!!viewed.size && <p className="text-xs text-soft">
      Hints viewed {Number(viewed.has("hint1")) + Number(viewed.has("hint2"))}/2
      {seen.length > 0 && " - Answer viewed in " + seen.join(", ")}
    </p>}
    {error && <p role="alert" className="text-warn">{error}</p>}
    <div aria-live="polite" className="space-y-2">
      {hints.map((hint,i) => <p key={i} className="rounded-lg bg-warn-tint p-3 text-sm text-warn">
        <strong>Hint {i+1}. </strong>{hint}
      </p>)}
    </div>
    {answer && <article className="rounded-lg bg-sunken p-4 space-y-3 text-sm">
      <h3 className="font-semibold text-brand-ink">{LANGUAGE_LABELS[selected]} solution</h3>
      <p>{answer.approach}</p>
      <p className="text-soft">Time {answer.time} &middot; Auxiliary space {answer.space} (excluding input and output)</p>
      <pre tabIndex={0} className="overflow-auto max-h-96 bg-sunken rounded-lg p-3 text-xs text-info"><code>{answer.code}</code></pre>
    </article>}
  </section>;
}

const solveCategories = [
  ["independent", "Independently", "text-good"],
  ["hints", "With hints", "text-warn"],
  ["answer", "After viewing the answer", "text-brand-ink"],
  ["unsolved", "Unsolved", "text-soft"],
  ["unknown", "Solved without recorded help history", "text-info"],
] as const;

function SolveBreakdown({ counts, compact = false }: { counts: SolveSummary; compact?: boolean }) {
  if (!counts) return null;
  return (
    <section aria-label="First solve summary" className="w-full border-t border-line pt-3">
      <h3 className={compact ? "mb-2 text-xs text-soft" : "mb-3 text-lg font-semibold"}>
        First solve summary
      </h3>
      <dl className={compact ? "flex flex-wrap gap-x-5 gap-y-2" : "grid grid-cols-2 gap-3 sm:grid-cols-4"}>
        {solveCategories.map(([key, label, color]) => {
          if (key === "unknown" && !counts.unknown) return null;
          return (
            <div key={key} className={compact ? "flex items-center gap-2" :
              "flex flex-col justify-between rounded-lg bg-sunken p-4" + (key === "unknown" ? " col-span-full" : "")}>
              <dt className="text-sm text-ink">{label}</dt>
              <dd className={color + " font-semibold tabular-nums " + (compact ? "text-base" : "mt-1 text-2xl")}>
                {counts[key]}
              </dd>
            </div>
          );
        })}
      </dl>
    </section>
  );
}
