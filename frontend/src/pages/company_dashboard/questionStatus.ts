import type {
  AssessmentQuestionReviewStatus,
  AssessmentQuestionValidationStatus,
} from "../../lib/questions";

export const QUESTION_REVIEW_STATUS_LABELS: Record<
  AssessmentQuestionReviewStatus,
  string
> = {
  draft: "Draft",
  approved: "Approved",
  rejected: "Rejected",
};

export const QUESTION_VALIDATION_STATUS_LABELS: Record<
  AssessmentQuestionValidationStatus,
  string
> = {
  pending: "Validation pending",
  valid: "Valid",
  invalid: "Invalid",
  needs_review: "Needs review",
};

export function questionReviewBadgeClass(
  status: AssessmentQuestionReviewStatus
): string {
  if (status === "approved") {
    return "bg-green-100 text-green-700 dark:bg-green-500/20 dark:text-green-400";
  }
  if (status === "rejected") {
    return "bg-red-100 text-red-700 dark:bg-red-500/20 dark:text-red-400";
  }
  return "bg-yellow-100 text-yellow-700 dark:bg-yellow-500/20 dark:text-yellow-400";
}

export function questionValidationBadgeClass(
  status: AssessmentQuestionValidationStatus
): string {
  if (status === "valid") {
    return "bg-green-100 text-green-700 dark:bg-green-500/20 dark:text-green-400";
  }
  if (status === "invalid") {
    return "bg-red-100 text-red-700 dark:bg-red-500/20 dark:text-red-400";
  }
  if (status === "needs_review") {
    return "bg-orange-100 text-orange-700 dark:bg-orange-500/20 dark:text-orange-400";
  }
  return "bg-gray-100 text-gray-700 dark:bg-gray-800 dark:text-gray-300";
}

export function validationNotesMessage(
  notes: Record<string, unknown> | null
): string | null {
  if (!notes) return null;

  const errors = notes.errors;
  if (Array.isArray(errors) && errors.length > 0) {
    return errors.map((error) => String(error)).join("; ");
  }

  if (typeof notes.message === "string" && notes.message.trim()) {
    return notes.message;
  }

  return null;
}
