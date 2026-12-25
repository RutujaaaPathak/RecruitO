import { api } from "./api";
import type {
  AssessmentSectionType,
  AssessmentStatus,
  AssessmentType,
} from "./assessments";
import type {
  AssessmentQuestionType,
  QuestionTestCase,
} from "./questions";

export const ASSESSMENT_PAPER_SNAPSHOT_VERSION = 1;

export interface AssessmentPaperSnapshotQuestion {
  id: number;
  question_type: AssessmentQuestionType;
  question_text: string;
  question_order: number;
  options: string[] | null;
  correct_index: number | null;
  marks: number | null;
  explanation: string | null;
  title: string | null;
  category: string | null;
  difficulty: string | null;
  input_format: string | null;
  output_format: string | null;
  constraints: string | null;
  sample_cases: QuestionTestCase[] | null;
  hidden_cases: QuestionTestCase[] | null;
  time_limit_seconds: number | null;
  supported_languages: string[] | null;
}

export interface AssessmentPaperSnapshotSection {
  id: number;
  section_type: AssessmentSectionType;
  title: string;
  section_order: number;
  marks: number | null;
  settings: Record<string, unknown> | null;
  questions: AssessmentPaperSnapshotQuestion[];
}

export interface AssessmentPaperSnapshotAssessment {
  id: number;
  title: string;
  description: string | null;
  instructions: string | null;
  assessment_type: AssessmentType | null;
  status: AssessmentStatus | null;
  duration_minutes: number | null;
  starts_at: string | null;
  ends_at: string | null;
}

export interface AssessmentPaperSnapshot {
  version: number;
  assessment_id: number;
  captured_at: string;
  assessment: AssessmentPaperSnapshotAssessment;
  sections: AssessmentPaperSnapshotSection[];
}

export interface AssessmentAssignmentPaper {
  paper_snapshot: AssessmentPaperSnapshot | null;
  paper_version: number;
}

export type AssessmentAssignmentStatus =
  | "assigned"
  | "in_progress"
  | "submitted";

export interface AssessmentAssignment {
  id: number;
  assessment_id: number;
  candidate_id: number;
  status: AssessmentAssignmentStatus;
  assigned_at: string;
  started_at: string | null;
  submitted_at: string | null;
  created_at: string;
  updated_at: string;
  candidate_name: string | null;
  candidate_email: string | null;
  assessment_title: string | null;
}

export const ASSIGNMENT_STATUS_LABELS: Record<
  AssessmentAssignmentStatus,
  string
> = {
  assigned: "Assigned",
  in_progress: "In Progress",
  submitted: "Submitted",
};

export function assignmentStatusBadgeClass(
  status: AssessmentAssignmentStatus
): string {
  if (status === "submitted") {
    return "bg-green-100 text-green-700 dark:bg-green-500/20 dark:text-green-400";
  }
  if (status === "in_progress") {
    return "bg-yellow-100 text-yellow-700 dark:bg-yellow-500/20 dark:text-yellow-400";
  }
  return "bg-indigo-100 text-indigo-700 dark:bg-indigo-500/20 dark:text-indigo-400";
}

export function listAssignments(
  assessmentId: number
): Promise<AssessmentAssignment[]> {
  return api.get<AssessmentAssignment[]>(
    `/assessments/${assessmentId}/assignments`
  );
}

export function assignCandidates(
  assessmentId: number,
  candidateIds: number[]
): Promise<AssessmentAssignment[]> {
  return api.post<AssessmentAssignment[]>(
    `/assessments/${assessmentId}/assignments`,
    { candidate_ids: candidateIds }
  );
}

export function removeAssignment(
  assessmentId: number,
  assignmentId: number
): Promise<void> {
  return api.del<void>(
    `/assessments/${assessmentId}/assignments/${assignmentId}`
  );
}