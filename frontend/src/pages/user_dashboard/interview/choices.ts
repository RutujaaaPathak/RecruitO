export type InterviewType = "technical" | "hr";

export interface Focus {
  skills?: string[];
  sections?: string[];
  level?: Level;
  /** The skill or section of each question, in order. */
  labels: string[];
}

export interface Choice {
  skills?: string[];
  sections?: string[];
  level?: Level;
  count: number;
}

export type Level = "beginner" | "intermediate" | "advanced";

/** What the interview was about, for lists and headings. */
export function subject(s: { focus?: Focus | null; job_title: string | null }): string {
  const parts = s.focus?.skills ?? s.focus?.sections;
  return parts?.length ? parts.join(", ") : s.job_title || "Interview";
}
