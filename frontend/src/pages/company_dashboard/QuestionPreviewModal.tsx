import { Check, Pencil  } from "lucide-react";
import { AssessmentQuestion } from "../../lib/questions";
import { formatDateTime } from "../../lib/assessments";
import {
  QUESTION_REVIEW_STATUS_LABELS,
  QUESTION_VALIDATION_STATUS_LABELS,
  questionReviewBadgeClass,
  questionValidationBadgeClass,
  validationNotesMessage,
} from "./questionStatus";
import { Modal } from "../../components/system/Modal";
import { badge, button, chip } from "../../components/system/styles";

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
      <p className="text-sm font-medium text-ink mb-2">
        {title}
      </p>
      {!cases || cases.length === 0 ? (
        <p className="text-xs text-soft">None</p>
      ) : (
        <div className="space-y-2">
          {cases.map((testCase, index) => (
            <div
              key={index}
              className="rounded-lg border border-line p-3 space-y-2"
            >
              <p className="text-xs font-medium text-soft">
                Case {index + 1}
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <div>
                  <p className="text-xs text-soft mb-1">
                    Input
                  </p>
                  <pre className="whitespace-pre-wrap break-words rounded-lg bg-sunken p-2 text-xs text-ink">
                    {testCase.input}
                  </pre>
                </div>
                <div>
                  <p className="text-xs text-soft mb-1">
                    Expected
                  </p>
                  <pre className="whitespace-pre-wrap break-words rounded-lg bg-sunken p-2 text-xs text-ink">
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
    <Modal title="Question Preview" size="lg" closeLabel="Close question preview" onClose={onClose}>
            <div className="flex flex-wrap items-center gap-2">
              <span
                className={`${badge} ${questionReviewBadgeClass(
                  question.review_status
                )}`}
              >
                {QUESTION_REVIEW_STATUS_LABELS[question.review_status]}
              </span>
              <span
                className={`${badge} ${questionValidationBadgeClass(
                  question.validation_status
                )}`}
              >
                {QUESTION_VALIDATION_STATUS_LABELS[question.validation_status]}
              </span>
              {question.source === "ai" && (
                <span className={badge + " bg-brand-tint text-brand-ink"}>
                  AI generated
                </span>
              )}
            </div>

        <div className="flex flex-wrap gap-2 text-xs">
          <span className={chip}>
            {question.question_type === "mcq" ? "Multiple choice" : "Coding"}
          </span>
          {question.category && (
            <span className={chip}>
              Topic: {question.category}
            </span>
          )}
          {question.difficulty && (
            <span className={chip + " capitalize"}>
              Difficulty: {question.difficulty}
            </span>
          )}
          {question.marks != null && (
            <span className={chip}>
              {question.marks} marks
            </span>
          )}
        </div>

        {question.title && (
          <h4 className="text-base font-semibold text-ink">
            {question.title}
          </h4>
        )}

        <div>
          <p className="text-sm font-medium text-ink mb-2">
            Question
          </p>
          <p className="whitespace-pre-wrap text-sm text-ink rounded-lg border border-line p-4">
            {question.question_text}
          </p>
        </div>

        {validationMessage && (
          <div className="rounded-lg bg-bad-tint border border-transparent p-3 text-xs text-bad">
            <p className="font-medium mb-1">Validation issue</p>
            <p>{validationMessage}</p>
          </div>
        )}

        {question.question_type === "mcq" && (
          <div>
            <p className="text-sm font-medium text-ink mb-2">
              Options
            </p>
            <div className="space-y-2">
              {(question.options ?? []).map((option, index) => {
                const isCorrect = question.correct_index === index;
                return (
                  <div
                    key={index}
                    className={`flex items-start gap-3 rounded-lg border p-3 text-sm ${
                      isCorrect
                        ? "border-good/40 bg-good-tint text-good"
                        : "border-line text-ink"
                    }`}
                  >
                    <span className="w-6 h-6 shrink-0 rounded-full bg-sunken flex items-center justify-center text-xs font-semibold">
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
              <p className="rounded-lg bg-brand-tint p-3 text-sm">
                {Array.isArray(question.validation_notes?.verified_languages)
                  ? "Docker verified " + String(question.validation_notes.verified_cases) + " cases in " +
                    question.validation_notes.verified_languages.join(", ") + ". Review the statement and edge cases before approval."
                  : "This problem was edited. Recheck the examples and hidden cases before approving."}
              </p>
            )}
            {question.input_format && (
              <div>
                <p className="text-sm font-medium text-ink mb-1">
                  Input Format
                </p>
                <p className="text-sm whitespace-pre-wrap text-soft">
                  {question.input_format}
                </p>
              </div>
            )}
            {question.output_format && (
              <div>
                <p className="text-sm font-medium text-ink mb-1">
                  Output Format
                </p>
                <p className="text-sm whitespace-pre-wrap text-soft">
                  {question.output_format}
                </p>
              </div>
            )}
            {question.constraints && (
              <div>
                <p className="text-sm font-medium text-ink mb-1">
                  Constraints
                </p>
                <p className="text-sm whitespace-pre-wrap text-soft">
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
            <p className="text-sm font-medium text-ink mb-2">
              Explanation
            </p>
            <p className="text-sm whitespace-pre-wrap text-soft rounded-lg bg-sunken p-3">
              {question.explanation}
            </p>
          </div>
        )}

        {(question.source === "ai" ||
          question.generated_at ||
          question.reviewed_at) && (
          <div className="rounded-lg border border-line p-3 space-y-1 text-xs text-soft">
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
            className={button.secondary}
          >
            Close
          </button>
          <button
            onClick={() => onEdit(question)}
            className={button.primary}
          >
            <Pencil size={14} />
            Edit Question
          </button>
        </div>
    </Modal>
  );
}
