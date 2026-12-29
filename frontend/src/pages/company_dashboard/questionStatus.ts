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
    return "bg-good-tint text-good";
  }
  if (status === "rejected") {
    return "bg-bad-tint text-bad";
  }
  return "bg-warn-tint text-warn";
}

export function questionValidationBadgeClass(
  status: AssessmentQuestionValidationStatus
): string {
  if (status === "valid") {
    return "bg-good-tint text-good";
  }
  if (status === "invalid") {
    return "bg-bad-tint text-bad";
  }
  if (status === "needs_review") {
    return "bg-warn-tint text-warn";
  }
  return "bg-sunken text-ink";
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
