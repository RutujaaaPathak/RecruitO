import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { RefreshCw, Search  } from "lucide-react";
import {
  AssessmentQuestionResult,
  AssessmentResult,
  AssessmentResultDetail,
  SECTION_TYPE_LABELS,
  formatDateTime,
  getAssessmentResult,
  listAssessmentResults,
} from "../../lib/assessments";
import {
  ASSIGNMENT_STATUS_LABELS,
  AssessmentAssignmentStatus,
  assignmentStatusBadgeClass,
} from "../../lib/assignments";
import { Notice } from "../../components/system";
import { Modal } from "../../components/system/Modal";
import { badge, button, field, heading,  number, table } from "../../components/system/styles";

interface AssessmentResultsProps {
  assessmentId: number;
  refreshSignal?: number;
}

const STATUS_FILTERS: Array<{
  value: "all" | AssessmentAssignmentStatus;
  label: string;
}> = [
  { value: "all", label: "All statuses" },
  { value: "assigned", label: "Assigned" },
  { value: "in_progress", label: "In Progress" },
  { value: "submitted", label: "Submitted" },
];

const inputClass = field;

function resultErrorMessage(e: unknown, fallback: string): string {
  const status = (e as { status?: number }).status;
  if (status === 403) {
    return "You do not have permission to view these results.";
  }
  if (status === 404) {
    return "No results were found for this assessment.";
  }
  return e instanceof Error ? e.message : fallback;
}

function percentageBadgeClass(percentage: number, maximum: number): string {
  if (maximum <= 0) {
    return "bg-sunken text-soft";
  }
  if (percentage >= 80) {
    return "bg-good-tint text-good";
  }
  if (percentage >= 50) {
    return "bg-warn-tint text-warn";
  }
  return "bg-bad-tint text-bad";
}

function progressBarClass(percentage: number): string {
  if (percentage >= 80) return "bg-good";
  if (percentage >= 50) return "bg-warn";
  return "bg-bad";
}

function ProgressBar({ percentage }: { percentage: number }): JSX.Element {
  const clamped = Math.max(0, Math.min(100, percentage));
  return (
    <div className="h-2 w-full rounded-full bg-sunken overflow-hidden">
      <div
        className={`h-full rounded-full transition-all ${progressBarClass(
          percentage
        )}`}
        style={{ width: `${clamped}%` }}
      />
    </div>
  );
}

function questionVerdict(q: AssessmentQuestionResult): {
  label: string;
  className: string;
} {
  if (!q.answered) {
    return {
      label: "Not Answered",
      className:
        "bg-sunken text-soft",
    };
  }
  if (q.question_type === "interview") return {label:"Evaluated",className:"bg-brand-tint text-brand-ink"};
  if (q.question_type === "coding") {
    if (q.status === "pending" || q.status === "void") {
      return {
        label: q.status === "pending" ? "Not graded yet" : "Not counted",
        className:
          "bg-sunken text-soft",
      };
    }
    if (q.status === "passed") {
      return {
        label: "Passed",
        className:
          "bg-good-tint text-good",
      };
    }
    if (q.status === "failed") {
      return {
        label: "Failed",
        className:
          "bg-bad-tint text-bad",
      };
    }
    if (q.status === "error") {
      return {
        label: "Error",
        className:
          "bg-warn-tint text-warn",
      };
    }
    return {
      label: "Answered",
      className:
        "bg-brand-tint text-brand-ink",
    };
  }
  if (q.correct) {
    return {
      label: "Correct",
      className:
        "bg-good-tint text-good",
    };
  }
  return {
    label: "Incorrect",
    className:
      "bg-bad-tint text-bad",
  };
}

function Info({ label, value }: { label: string; value: string }): JSX.Element {
  return (
    <div>
      <p className="text-soft">{label}</p>
      <p className="text-ink font-medium mt-1">
        {value}
      </p>
    </div>
  );
}

export default function AssessmentResults({
  assessmentId,
  refreshSignal = 0,
}: AssessmentResultsProps): JSX.Element {
  const [results, setResults] = useState<AssessmentResult[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState<string>("");
  const [statusFilter, setStatusFilter] = useState<
    "all" | AssessmentAssignmentStatus
  >("all");
  const [selected, setSelected] = useState<{
    assignmentId: number;
    candidateName: string;
  } | null>(null);

  const load = useCallback(
    async (mode: "initial" | "refresh"): Promise<void> => {
      if (mode === "initial") {
        setLoading(true);
      } else {
        setRefreshing(true);
      }
      try {
        const data = await listAssessmentResults(assessmentId);
        setResults(data);
        setError(null);
      } catch (e) {
        setError(resultErrorMessage(e, "Failed to load results"));
      } finally {
        if (mode === "initial") {
          setLoading(false);
        } else {
          setRefreshing(false);
        }
      }
    },
    [assessmentId]
  );

  const firstRun = useRef(true);

  useEffect(() => {
    if (firstRun.current) {
      firstRun.current = false;
      void load("initial");
    } else {
      void load("refresh");
    }
  }, [refreshSignal, load]);

  const filteredResults = useMemo(() => {
    const query = search.trim().toLowerCase();
    return results.filter((result) => {
      if (statusFilter !== "all" && result.status !== statusFilter) {
        return false;
      }
      if (!query) return true;
      const haystack = [
        result.candidate_name || "",
        result.candidate_email || "",
      ]
        .join(" ")
        .toLowerCase();
      return haystack.includes(query);
    });
  }, [results, search, statusFilter]);

  return (
    <div
      className="bg-surface border border-line rounded-xl overflow-hidden shadow-panel"
    >
      <div className="flex flex-wrap items-center justify-between gap-3 px-5 pb-3 pt-4">
        <h3 className={heading}>
          Results
        </h3>

        <button
          onClick={() => void load("refresh")}
          disabled={refreshing}
          className={button.primary}
        >
          <RefreshCw size={16} className={refreshing ? "animate-spin" : ""} />
          Refresh
        </button>
      </div>

      <p className="px-5 pb-4 text-sm text-soft">
        Results are read from the assessment's recorded answers and never
        recomputed on the client. Click a candidate to view their detail.
      </p>

      {error && (
        <Notice tone="bad" onDismiss={() => setError(null)} dismissLabel="Dismiss error" className="mx-5 mb-4">{error}</Notice>
      )}

      {loading ? (
        <p className="px-5 pb-5 text-soft text-sm">
          Loading results...
        </p>
      ) : results.length === 0 ? (
        <p className="px-5 pb-5 text-soft text-sm">
          No results yet. Results appear once candidates are assigned to this
          assessment.
        </p>
      ) : (
        <>
          <div className="px-5 pb-4 flex flex-col md:flex-row gap-3">
            <div className="relative flex-1">
              <Search
                size={16}
                className="absolute left-3 top-1/2 -translate-y-1/2 text-faint pointer-events-none"
              />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search by candidate name or email"
                className={`${inputClass} pl-9`}
              />
            </div>

            <select
              value={statusFilter}
              onChange={(e) =>
                setStatusFilter(
                  e.target.value as "all" | AssessmentAssignmentStatus
                )
              }
              className={`${inputClass} md:w-56`}
            >
              {STATUS_FILTERS.map((filter) => (
                <option key={filter.value} value={filter.value}>
                  {filter.label}
                </option>
              ))}
            </select>
          </div>

          {filteredResults.length === 0 ? (
            <p className="px-5 pb-5 text-soft text-sm">
              No candidates match your search or filter.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className={table.root}>
                <thead className={table.head}
                >
                  <tr>
                    <th scope="col" className={table.th}>Candidate</th>
                    <th scope="col" className={table.th}>Status</th>
                    <th scope="col" className={table.th}>Started</th>
                    <th scope="col" className={table.th}>Submitted</th>
                    <th scope="col" className={table.th}>Answered</th>
                    <th scope="col" className={table.th}>Score</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredResults.map((result) => {
                    const displayName =
                      result.candidate_name ||
                      `Candidate ${result.candidate_id}`;
                    return (
                      <tr
                        key={result.assignment_id}
                        onClick={() =>
                          setSelected({
                            assignmentId: result.assignment_id,
                            candidateName: displayName,
                          })
                        }
                        className={table.row + " cursor-pointer"}
                      >
                        <td className={table.td}>
                          <p className="font-medium text-ink">
                            {displayName}
                          </p>
                          <p className="text-xs text-soft">
                            {result.candidate_email} · Assignment #{result.assignment_id}
                          </p>
                        </td>

                        <td className={table.td}>
                          <span
                            className={`${badge} ${assignmentStatusBadgeClass(
                              result.status
                            )}`}
                          >
                            {ASSIGNMENT_STATUS_LABELS[result.status]}
                          </span>
                        </td>

                        <td className={table.td + " whitespace-nowrap tabular-nums"}>
                          {result.started_at
                            ? formatDateTime(result.started_at)
                            : "—"}
                        </td>
                        <td className={table.td + " whitespace-nowrap tabular-nums"}>
                          {result.submitted_at
                            ? formatDateTime(result.submitted_at)
                            : "—"}
                        </td>
                        <td className={table.td + " whitespace-nowrap tabular-nums"}>
                          {result.answered_questions}/{result.total_questions}
                        </td>
                        <td className={table.td}>
                          <div className="flex items-center gap-3">
                            <span className="text-sm font-medium text-ink">
                              {result.total_score}/{result.maximum_score}
                            </span>
                            <span
                              className={`${badge} ${percentageBadgeClass(
                                result.percentage,
                                result.maximum_score
                              )}`}
                            >
                              {result.percentage}%
                            </span>
                            {result.grading && result.grading !== "final" && (
                              <span className="text-xs text-warn">
                                {result.grading === "pending" ? "Still being graded" : "Not final, system fault"}
                              </span>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}

      {selected && (
        <ResultDetailModal
          assessmentId={assessmentId}
          assignmentId={selected.assignmentId}
          candidateName={selected.candidateName}
          onClose={() => setSelected(null)}
        />
      )}
    </div>
  );
}

function ResultDetailModal({
  assessmentId,
  assignmentId,
  candidateName,
  onClose,
}: {
  assessmentId: number;
  assignmentId: number;
  candidateName: string;
  onClose: () => void;
}): JSX.Element {
  const [detail, setDetail] = useState<AssessmentResultDetail | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const loadDetail = useCallback(async (): Promise<void> => {
    setLoading(true);
    setError(null);
    try {
      const data = await getAssessmentResult(assessmentId, assignmentId);
      setDetail(data);
    } catch (e) {
      setError(resultErrorMessage(e, "Failed to load this candidate's results"));
    } finally {
      setLoading(false);
    }
  }, [assessmentId, assignmentId]);

  useEffect(() => {
    void loadDetail();
  }, [loadDetail]);

  const sectionsWithQuestions = useMemo(() => {
    if (!detail) return [];
    const bySection = new Map<number, AssessmentQuestionResult[]>();
    for (const question of detail.questions) {
      const list = bySection.get(question.section_id) ?? [];
      list.push(question);
      bySection.set(question.section_id, list);
    }
    return detail.sections.map((section) => ({
      section,
      questions: bySection.get(section.section_id) ?? [],
    }));
  }, [detail]);

  return (
    <Modal title={candidateName} text="Candidate Results" size="xl" onClose={onClose}>
          {loading && (
            <p className="text-sm text-soft">
              Loading results...
            </p>
          )}

          {!loading && error && (
            <div className="text-sm">
              <p className="text-bad">{error}</p>
              <button
                onClick={() => void loadDetail()}
                className={button.secondary + " mt-3"}
              >
                Retry
              </button>
            </div>
          )}

          {!loading && !error && detail && (
            <div className="space-y-6">
              <div
                className="rounded-xl border border-line p-5 space-y-4"
              >
                <div className="flex items-center justify-between gap-3">
                  <p className="text-[15px] font-semibold text-ink">
                    {detail.assessment_title}
                  </p>
                  <span
                    className={`${badge} ${assignmentStatusBadgeClass(
                      detail.status
                    )}`}
                  >
                    {ASSIGNMENT_STATUS_LABELS[detail.status]}
                  </span>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-6 text-sm">
                  <Info
                    label="Candidate"
                    value={`${detail.candidate_name || ""}${
                      detail.candidate_email ? ` • ${detail.candidate_email}` : ""
                    }`}
                  />
                  <Info
                    label="Started"
                    value={
                      detail.started_at
                        ? formatDateTime(detail.started_at)
                        : "Not started"
                    }
                  />
                  <Info
                    label="Submitted"
                    value={
                      detail.submitted_at
                        ? formatDateTime(detail.submitted_at)
                        : "Not submitted"
                    }
                  />
                  <Info
                    label="Answered"
                    value={`${detail.answered_questions}/${detail.total_questions}`}
                  />
                  <Info
                    label="Marks"
                    value={`${detail.total_score}/${detail.maximum_score}`}
                  />
                  <div>
                    <p className="text-soft">Score</p>
                    <span
                      className={`${badge} mt-1 ${percentageBadgeClass(
                        detail.percentage,
                        detail.maximum_score
                      )}`}
                    >
                      {detail.percentage}%
                    </span>
                  </div>
                </div>
              </div>

              <div
                className="rounded-xl border border-line overflow-hidden"
              >
                <div className="px-5 py-4">
                  <p className={heading}>
                    Section Performance
                  </p>
                  {detail.evaluation_summary && <p className="mt-3 text-sm leading-6">{detail.evaluation_summary}</p>}
                </div>
                {sectionsWithQuestions.length === 0 ? (
                  <p className="px-5 pb-5 text-sm text-soft">
                    No scored sections for this assessment.
                  </p>
                ) : (
                  <ul>
                    {sectionsWithQuestions.map(({ section }) => (
                      <li
                        key={section.section_id}
                        className="border-t border-line"
                      >
                        <div className="px-5 py-4">
                          <div className="flex items-center justify-between gap-3">
                            <p className="flex flex-wrap items-center gap-x-2 text-sm font-medium text-ink">
                              <span
                                className={number}
                              >
                                {section.section_order}
                              </span>
                              {section.title}
                              <span className="text-xs font-normal text-soft">
                                {SECTION_TYPE_LABELS[section.section_type]}
                              </span>
                            </p>
                            <p className="text-sm font-medium text-ink shrink-0">
                              {section.total_score}/{section.maximum_score} marks
                            </p>
                          </div>

                          <div className="mt-2 flex items-center gap-3">
                            <div className="flex-1">
                              <ProgressBar percentage={section.percentage} />
                            </div>
                            <p className="text-xs text-soft shrink-0">
                              {section.answered_questions}/
                              {section.total_questions} answered •{" "}
                              {section.percentage}%
                            </p>
                          </div>
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div
                className="rounded-xl border border-line overflow-hidden"
              >
                <div className="px-5 py-4">
                  <p className={heading}>
                    Question-wise Results
                  </p>
                </div>
                {detail.questions.length === 0 ? (
                  <p className="px-5 pb-5 text-sm text-soft">
                    No questions recorded for this assessment.
                  </p>
                ) : (
                  <ul>
                    {sectionsWithQuestions.map(({ section, questions }) => (
                      <li key={section.section_id}>
                        <p className="px-5 pt-4 pb-2 text-sm font-semibold text-ink">
                          {section.title}
                        </p>
                        <ul>
                          {questions.map((question) => {
                            const verdict = questionVerdict(question);
                            return (
                              <li
                                key={question.question_id}
                                className="border-t border-line px-5 py-4"
                              >
                                <div className="flex items-start gap-4">
                                  <span
                                    className={number + " mt-0.5"}
                                  >
                                    {question.question_order}
                                  </span>

                                  <div className="flex-1 min-w-0">
                                    <p className="text-sm font-medium text-ink">
                                      {question.question_text}
                                      {question.evaluation_method && <small className="block mt-2">{question.evaluation_method}</small>}
                                    </p>
                                    <p className="text-xs text-soft">
                                      {question.question_type === "coding"
                                        ? "Coding"
                                        : question.question_type === "interview" ? "Spoken" : "MCQ"}
                                      {question.title &&
                                        ` • ${question.title}`}
                                      {question.category &&
                                        ` • ${question.category}`}
                                      {question.answered_at &&
                                        ` • Answered ${formatDateTime(
                                          question.answered_at
                                        )}`}
                                    </p>

                                    {question.question_type === "coding" &&
                                      question.answered &&
                                      question.status !== "error" &&
                                      question.total_cases != null && (
                                        <p className="mt-1 text-xs text-soft">
                                          {question.passed_cases ?? 0}/
                                          {question.total_cases} cases passed
                                          {question.execution_time_ms != null &&
                                            ` • ${question.execution_time_ms} ms`}
                                        </p>
                                      )}
                                  </div>

                                  <div className="shrink-0 text-right">
                                    <span
                                      className={`${badge} ${verdict.className}`}
                                    >
                                      {verdict.label}
                                    </span>
                                    <p className="mt-1 text-sm font-medium text-ink">
                                      {question.earned_score}/
                                      {question.max_score} marks
                                    </p>
                                    {question.max_score > 0 && (
                                      <p className="text-xs text-soft">
                                        {question.percentage}%
                                      </p>
                                    )}
                                  </div>
                                </div>
                              </li>
                            );
                          })}
                        </ul>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          )}
    </Modal>
  );
}