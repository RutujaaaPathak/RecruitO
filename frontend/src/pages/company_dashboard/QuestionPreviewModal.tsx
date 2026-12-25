import { Check, Pencil, X } from "lucide-react";
import { AssessmentQuestion } from "../../lib/questions";
import { formatDateTime } from "../../lib/assessments";
import {
  QUESTION_REVIEW_STATUS_LABELS,
  QUESTION_VALIDATION_STATUS_LABELS,
  questionReviewBadgeClass,
  questionValidationBadgeClass,
  validationNotesMessage,
} from "./questionStatus";

interface QuestionPreviewModalProps {
  question: AssessmentQuestion;
  onClose: () => void;
  onEdit: (question: AssessmentQuestion) => void;
}

function TestCaseList({
  title,
  cases,
}: {
  title: string;
  cases: AssessmentQuestion["sample_cases"];
}) {
  return (
    <div>
      <p className="text-sm font-medium text-gray-700 dark:text-gray-300 mb-2">
        {title}
      </p>
      {!cases || cases.length === 0 ? (
        <p className="text-xs text-gray-500 dark:text-gray-400">None</p>
      ) : (
        <div className="space-y-2">
          {cases.map((testCase, index) => (
            <div
              key={index}
              className="rounded-lg border border-gray-200 dark:border-gray-800 p-3 space-y-2"
            >
              <p className="text-xs font-medium text-gray-500 dark:text-gray-400">
                Case {index + 1}
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <div>
                  <p className="text-xs text-gray-500 dark:text-gray-400 mb-1">
                    Input
                  </p>
                  <pre className="whitespace-pre-wrap break-words rounded-lg bg-gray-100 dark:bg-gray-800 p-2 text-xs text-gray-700 dark:text-gray-300">
                    {testCase.input}
                  </pre>
                </div>
                <div>
                  <p className="text-xs text-gray-500 dark:text-gray-400 mb-1">
                    Expected
                  </p>
                  <pre className="whitespace-pre-wrap break-words rounded-lg bg-gray-100 dark:bg-gray-800 p-2 text-xs text-gray-700 dark:text-gray-300">
                    {testCase.expected}
                  </pre>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export default function QuestionPreviewModal({
  question,
  onClose,
  onEdit,
}: QuestionPreviewModalProps) {
  const validationMessage = validationNotesMessage(question.validation_notes);

  return (
    <div className="fixed inset-0 bg-black/40 backdrop-blur-sm flex items-center justify-center z-50 px-4">
      <div
        className="
          bg-white dark:bg-gray-900
          w-full max-w-2xl max-h-[90vh] overflow-y-auto
          rounded-2xl p-6
          border border-gray-200 dark:border-gray-800
          shadow-xl space-y-5
        "
      >
        <div className="flex justify-between items-start gap-4">
          <div className="min-w-0">
            <h3 className="text-gray-900 dark:text-white text-lg font-semibold">
              Question Preview
            </h3>
            <div className="flex flex-wrap items-center gap-2 mt-2">
              <span
                className={`px-2.5 py-1 rounded-full text-xs font-medium ${questionReviewBadgeClass(
                  question.review_status
                )}`}
              >
                {QUESTION_REVIEW_STATUS_LABELS[question.review_status]}
              </span>
              <span
                className={`px-2.5 py-1 rounded-full text-xs font-medium ${questionValidationBadgeClass(
                  question.validation_status
                )}`}
              >
                {QUESTION_VALIDATION_STATUS_LABELS[question.validation_status]}
              </span>
              {question.source === "ai" && (
                <span className="px-2.5 py-1 rounded-full text-xs font-medium bg-indigo-100 text-indigo-700 dark:bg-indigo-500/20 dark:text-indigo-400">
                  AI generated
                </span>
              )}
            </div>
          </div>
          <button onClick={onClose} aria-label="Close question preview">
            <X className="text-gray-500 dark:text-gray-400 hover:text-gray-900 dark:hover:text-white" />
          </button>
        </div>

        <div className="flex flex-wrap gap-2 text-xs">
          <span className="rounded-lg bg-gray-100 dark:bg-gray-800 px-2.5 py-1 text-gray-700 dark:text-gray-300">
            {question.question_type === "mcq" ? "Multiple choice" : "Coding"}
          </span>
          {question.category && (
            <span className="rounded-lg bg-gray-100 dark:bg-gray-800 px-2.5 py-1 text-gray-700 dark:text-gray-300">
              Topic: {question.category}
            </span>
          )}
          {question.difficulty && (
            <span className="rounded-lg bg-gray-100 dark:bg-gray-800 px-2.5 py-1 text-gray-700 dark:text-gray-300 capitalize">
              Difficulty: {question.difficulty}
            </span>
          )}
          {question.marks != null && (
            <span className="rounded-lg bg-gray-100 dark:bg-gray-800 px-2.5 py-1 text-gray-700 dark:text-gray-300">
              {question.marks} marks
            </span>
          )}
        </div>

        {question.title && (
          <h4 className="text-base font-semibold text-gray-900 dark:text-white">
            {question.title}
          </h4>
        )}

        <div>
          <p className="text-sm font-medium text-gray-700 dark:text-gray-300 mb-2">
            Question
          </p>
          <p className="whitespace-pre-wrap text-sm text-gray-900 dark:text-white rounded-xl border border-gray-200 dark:border-gray-800 p-4">
            {question.question_text}
          </p>
        </div>

        {validationMessage && (
          <div className="rounded-xl bg-red-500/10 border border-red-500/20 p-3 text-xs text-red-600 dark:text-red-400">
            <p className="font-medium mb-1">Validation issue</p>
            <p>{validationMessage}</p>
          </div>
        )}

        {question.question_type === "mcq" && (
          <div>
            <p className="text-sm font-medium text-gray-700 dark:text-gray-300 mb-2">
              Options
            </p>
            <div className="space-y-2">
              {(question.options ?? []).map((option, index) => {
                const isCorrect = question.correct_index === index;
                return (
                  <div
                    key={index}
                    className={`flex items-start gap-3 rounded-xl border p-3 text-sm ${
                      isCorrect
                        ? "border-green-500/40 bg-green-500/10 text-green-700 dark:text-green-300"
                        : "border-gray-200 dark:border-gray-800 text-gray-700 dark:text-gray-300"
                    }`}
                  >
                    <span className="w-6 h-6 shrink-0 rounded-full bg-gray-100 dark:bg-gray-800 flex items-center justify-center text-xs font-semibold">
                      {String.fromCharCode(65 + index)}
                    </span>
                    <span className="flex-1 whitespace-pre-wrap break-words">
                      {option}
                    </span>
                    {isCorrect && (
                      <span className="flex items-center gap-1 text-xs font-medium shrink-0">
                        <Check size={14} />
                        Correct
                      </span>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {question.question_type === "coding" && (
          <div className="space-y-3">
            {question.source === "ai" && (
              <p className="rounded-lg bg-indigo-500/10 p-3 text-sm">
                {Array.isArray(question.validation_notes?.verified_languages)
                  ? "Docker verified " + String(question.validation_notes.verified_cases) + " cases in " +
                    question.validation_notes.verified_languages.join(", ") + ". Review the statement and edge cases before approval."
                  : "This problem was edited. Recheck the examples and hidden cases before approving."}
              </p>
            )}
            {question.input_format && (
              <div>
                <p className="text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
                  Input Format
                </p>
                <p className="text-sm whitespace-pre-wrap text-gray-600 dark:text-gray-400">
                  {question.input_format}
                </p>
              </div>
            )}
            {question.output_format && (
              <div>
                <p className="text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
                  Output Format
                </p>
                <p className="text-sm whitespace-pre-wrap text-gray-600 dark:text-gray-400">
                  {question.output_format}
                </p>
              </div>
            )}
            {question.constraints && (
              <div>
                <p className="text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
                  Constraints
                </p>
                <p className="text-sm whitespace-pre-wrap text-gray-600 dark:text-gray-400">
                  {question.constraints}
                </p>
              </div>
            )}
            <TestCaseList title="Sample Test Cases" cases={question.sample_cases} />
            <TestCaseList title="Hidden Test Cases" cases={question.hidden_cases} />
          </div>
        )}

        {question.explanation && (
          <div>
            <p className="text-sm font-medium text-gray-700 dark:text-gray-300 mb-2">
              Explanation
            </p>
            <p className="text-sm whitespace-pre-wrap text-gray-600 dark:text-gray-400 rounded-xl bg-gray-100 dark:bg-gray-800 p-3">
              {question.explanation}
            </p>
          </div>
        )}

        {(question.source === "ai" ||
          question.generated_at ||
          question.reviewed_at) && (
          <div className="rounded-xl border border-gray-200 dark:border-gray-800 p-3 space-y-1 text-xs text-gray-500 dark:text-gray-400">
            {question.source === "ai" && (
              <p>
                Generated
                {question.model_used ? ` with ${question.model_used}` : ""}
                {question.generated_at
                  ? ` on ${formatDateTime(question.generated_at)}`
                  : ""}
              </p>
            )}
            {question.generation_job_id != null && (
              <p>Generation job #{question.generation_job_id}</p>
            )}
            {question.prompt_version && (
              <p>Prompt version: {question.prompt_version}</p>
            )}
            {question.reviewed_at && (
              <p>Reviewed on {formatDateTime(question.reviewed_at)}</p>
            )}
          </div>
        )}

        <div className="flex justify-end gap-3 pt-2">
          <button
            onClick={onClose}
            className="px-4 py-2 rounded-lg bg-gray-100 text-gray-700 hover:bg-gray-200 dark:bg-gray-800 dark:text-gray-300"
          >
            Close
          </button>
          <button
            onClick={() => onEdit(question)}
            className="flex items-center gap-2 px-4 py-2 rounded-lg bg-indigo-600 text-white hover:bg-indigo-700 transition"
          >
            <Pencil size={14} />
            Edit Question
          </button>
        </div>
      </div>
    </div>
  );
}
