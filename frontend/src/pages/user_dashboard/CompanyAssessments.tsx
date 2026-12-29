import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import VideoAnswerRecorder, { InterviewCamera, type Transcript } from "./VideoAnswerRecorder";
import { motion } from "framer-motion";
import {
  ArrowLeft,
  Braces,
  Check,
  ChevronLeft,
  ChevronRight,
  Clock,
  Cpu,
  FileText,
  HelpCircle,
  Lightbulb,
  ListChecks,
  Loader2,
  Play,
  RotateCcw,
  Send,
  Terminal,
  Trophy,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { PageHeader, Panel, PanelHeader, Tag } from "../../components/system";
import { button as buttonStyle } from "../../components/system/styles";
import McqQuestionCard from "../../components/McqQuestionCard";
import { api, NetworkError } from "../../lib/api";
import JobStatus from "../../components/JobStatus";
import { cancelJob, follow, sendCode, type Job } from "../../lib/execution";
import { apiTime, parseApiDate } from "../../lib/datetime";
import type { ApiDate } from "../../lib/datetime";
import { useAuthStore } from "../../store/AuthStore";

// ---------------------------------------------------------------------------
// Backend response shapes (mirror backend/app/schemas.py)
// ---------------------------------------------------------------------------

type Estimate = {topic:string; answered:number; ability:number|null; uncertainty:number|null};
type AdaptiveReport = {method:string; stop:string; missing:number; progression:string[]; overall:Estimate; skills:Estimate[]};
type Coaching = {adaptive?:AdaptiveReport; readiness:string; strengths:string[]; practice:string[]};

function Feedback({id}:{id:number}) {
  const [data,setData] = useState<Coaching>();
  const [failed,setFailed] = useState(false);
  useEffect(()=>{
    let active=true;
    api.get<Coaching>("/me/assessments/"+id+"/feedback")
      .then(value=>{if(active)setData(value)})
      .catch(()=>{if(active)setFailed(true)});
    return ()=>{active=false};
  },[id]);
  if(!data)return <p role="status">{failed?"Reopen this submission to retry feedback.":"Loading feedback..."}</p>;
  return <section className="rounded-xl border border-line p-5 space-y-3">
    <h2 className="text-lg font-semibold">Your preparation summary</h2>
    <p>Indicative readiness &mdash; {data.readiness}. The company makes the hiring decision.</p>
    <p>Strengths &mdash; {data.strengths.join(", ") || "No consistent strength demonstrated yet."}</p>
    {data.adaptive && <div className="space-y-3 rounded-lg bg-brand-tint p-4">
      <h3 className="font-semibold">{data.adaptive.method}</h3>
      <p>Stopped at {data.adaptive.stop} · {data.adaptive.missing} unanswered. Missing answers add no ability evidence.</p>
      <p>Ability is in logits relative to a medium item (0). Positive values suggest higher success. Smaller posterior SD means less uncertainty. These estimates do not certify competence.</p>
      {[data.adaptive.overall,...data.adaptive.skills].map((v,i)=>
        <div className="flex flex-wrap justify-between gap-2 border-t border-line pt-2" key={i}>
          <strong>{v.topic} · {v.answered} answered</strong>
          <span>{v.ability===null?"Need at least 3 responses":"Ability "+v.ability+" · SD "+v.uncertainty}</span>
        </div>)}
      <h4>Difficulty progression</h4>
      <ol className="flex flex-wrap gap-2">{data.adaptive.progression.map((d,i)=>
        <li className="rounded-lg bg-sunken px-2 py-1 text-sm" key={i}>{i+1} · {d}</li>)}</ol>
    </div>}
    <h3 className="font-semibold">Practice next</h3>
    <ul className="list-disc pl-5">{data.practice.map((tip,i)=><li key={i}>{tip}</li>)}</ul>
  </section>
}

type AssignmentStatus = "assigned" | "in_progress" | "submitted";
type QuestionType = "mcq" | "coding" | "interview";
type SectionType =
  | "aptitude"
  | "technical"
  | "coding"
  | "hr"
  | "technical_interview";

interface CandidateAssessmentAssignmentOut {
  id: number;
  assessment_id: number;
  title: string;
  description: string | null;
  instructions: string | null;
  company_name: string;
  duration_minutes: number | null;
  starts_at: string | null;
  ends_at: string | null;
  status: AssignmentStatus;
  // Why start would be rejected, verbatim from the backend (null = startable).
  unavailable_reason: string | null;
  assigned_at: string;
  started_at: string | null;
  submitted_at: string | null;
  created_at: string;
  updated_at: string;
}

interface CandidateAssessmentSectionOut {
  id: number;
  section_type: SectionType;
  title: string;
  section_order: number;
}

interface CandidateAssessmentAssignmentDetailOut
  extends CandidateAssessmentAssignmentOut {
  sections: CandidateAssessmentSectionOut[];
}

interface CandidateAssessmentQuestionOut {
  id: number;
  question_type: QuestionType;
  question_text: string;
  question_order: number;
  options: string[] | null;
  title: string | null;
  category: string | null;
  difficulty: string | null;
  input_format: string | null;
  output_format: string | null;
  constraints: string | null;
  sample_cases: Array<{ input: string; expected: string }> | null;
  time_limit_seconds: number | null;
  supported_languages: string[] | null;
}

interface CandidateAssessmentSectionDetailOut {
  id: number;
  section_type: SectionType;
  title: string;
  section_order: number;
  questions: CandidateAssessmentQuestionOut[];
}

interface AssessmentAnswerOut {
  question_id: number;
  question_type: QuestionType;
  selected_option: number | null;
  language: string | null;
  created_at: string;
  updated_at: string;
}

interface CandidateAssessmentStartOut {
  adaptive?: {position:number;limit:number} | null;
  attempt_id: number;
  assessment_id: number;
  title: string;
  description: string | null;
  instructions: string | null;
  company_name: string;
  status: AssignmentStatus;
  duration_minutes: number | null;
  started_at: string;
  deadline_at: string | null;
  starts_at: string | null;
  ends_at: string | null;
  sections: CandidateAssessmentSectionDetailOut[];
}

interface CandidateAssessmentAttemptOut extends CandidateAssessmentStartOut {
  answers: AssessmentAnswerOut[];
  work?: Job[];
  submitted_at: string | null;
}

interface CandidateAssessmentSubmitOut {
  attempt_id: number;
  assessment_id: number;
  status: AssignmentStatus;
  submitted_at: string | null;
  answered_count: number;
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

const CODING_LANGS = ["python", "java", "cpp"] as const;
type CodingLang = (typeof CODING_LANGS)[number];

const LANG_LABELS: Record<CodingLang, string> = {
  python: "Python",
  java: "Java",
  cpp: "C++",
};

const SECTION_LABELS: Record<SectionType, string> = {
  aptitude: "Aptitude",
  technical: "Technical",
  coding: "Coding",
  hr: "HR",
  technical_interview: "Technical Interview",
};

function sectionLabel(sectionType: SectionType): string {
  return SECTION_LABELS[sectionType] ?? sectionType.replace(/_/g, " ");
}

function errMessage(e: unknown, fallback: string): string {
  return e instanceof Error ? e.message : fallback;
}

function isExpiredError(e: unknown): boolean {
  return (
    typeof e === "object" &&
    e !== null &&
    (e as { status?: number }).status === 409
  );
}

function formatDate(iso: ApiDate): string {
  const date = parseApiDate(iso);
  if (!date) return "—";
  return date.toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

function formatDateTime(iso: ApiDate): string {
  const date = parseApiDate(iso);
  if (!date) return "—";
  return date.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

function formatTime(totalSeconds: number): string {
  const safe = Math.max(0, totalSeconds);
  const h = Math.floor(safe / 3600);
  const m = Math.floor((safe % 3600) / 60)
    .toString()
    .padStart(2, "0");
  const s = Math.floor(safe % 60)
    .toString()
    .padStart(2, "0");
  return `${h}:${m}:${s}`;
}

function defaultLang(q: CandidateAssessmentQuestionOut): string {
  const first = q.supported_languages?.[0] ?? "python";
  return CODING_LANGS.includes(first as CodingLang) ? first : "python";
}

function isWindowPending(a: CandidateAssessmentAssignmentOut): boolean {
  if (a.status !== "assigned") return false;
  const opensAt = apiTime(a.starts_at);
  return opensAt !== null && Date.now() < opensAt;
}

function isWindowOver(a: CandidateAssessmentAssignmentOut): boolean {
  if (a.status !== "assigned") return false;
  const closesAt = apiTime(a.ends_at);
  return closesAt !== null && Date.now() > closesAt;
}

/**
 * The moment a started attempt really ends: the earlier of the window end and
 * start + duration, exactly as the backend computes it for `deadline_at`. The
 * list rows carry no `deadline_at`, so derive it to avoid promising the
 * candidate time the server will refuse to grade.
 */
function effectiveDeadlineAt(a: CandidateAssessmentAssignmentOut): number | null {
  const startedAt = apiTime(a.started_at);
  const closesAt = apiTime(a.ends_at);
  if (startedAt === null) return closesAt;
  const fromDuration = a.duration_minutes
    ? startedAt + a.duration_minutes * 60_000
    : null;
  if (closesAt === null) return fromDuration;
  if (fromDuration === null) return closesAt;
  return Math.min(fromDuration, closesAt);
}

/**
 * Why this assignment cannot be started yet, or null when it can. Window
 * checks use the local clock so a page left open past the opening time unlocks
 * by itself; everything else comes from the backend's own reason so the UI
 * never offers a Start the server would reject.
 */
function startBlockedReason(a: CandidateAssessmentAssignmentOut): string | null {
  if (a.status !== "assigned") return null;
  if (isWindowPending(a)) {
    return `This assessment opens on ${formatDateTime(a.starts_at)}.`;
  }
  if (isWindowOver(a)) {
    return "The window for this assessment has closed.";
  }
  return a.unavailable_reason;
}

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------

type View = "loading" | "list" | "instructions" | "active" | "completed";

// Drafts are a per-candidate, per-assessment resilience net (the API never
// returns stored code), so the keys carry the signed-in account: a shared or
// lab browser must never hand one candidate's answers to the next.
function draftKeys(scope: string | null) {
  const prefix = `recruito.ca.${encodeURIComponent(scope ?? "anonymous")}`;
  return {
    mcq: (assessmentId: number) => `${prefix}.${assessmentId}.mcq`,
    code: (assessmentId: number, questionId: number) =>
      `${prefix}.${assessmentId}.code.${questionId}`,
    lang: (assessmentId: number, questionId: number) =>
      `${prefix}.${assessmentId}.lang.${questionId}`,
  };
}

export default function CompanyAssessments() {
  const [view, setView] = useState<View>("loading");
  const signedInEmail = useAuthStore((s) => s.email);
  const drafts = useMemo(() => draftKeys(signedInEmail), [signedInEmail]);

  const [assignments, setAssignments] = useState<
    CandidateAssessmentAssignmentOut[]
  >([]);
  const [selected, setSelected] =
    useState<CandidateAssessmentAssignmentOut | null>(null);
  const [detail, setDetail] =
    useState<CandidateAssessmentAssignmentDetailOut | null>(null);

  const [attempt, setAttempt] = useState<CandidateAssessmentAttemptOut | null>(
    null
  );

  const [initError, setInitError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const [beginning, setBeginning] = useState(false);

  // Attempt-local answer state (keyed by question id).
  const [mcqSelections, setMcqSelections] = useState<Record<number, number>>(
    {}
  );
  const [savedSelections, setSavedSelections] = useState<
    Record<number, number>
  >({});
  const [codeByQ, setCodeByQ] = useState<Record<number, string>>({});
  const [langByQ, setLangByQ] = useState<Record<number, string>>({});
  const [savedCode, setSavedCode] = useState<Record<number, string>>({});
  const [savedLang, setSavedLang] = useState<Record<number, string>>({});
  const [verdictByQ, setVerdictByQ] = useState<
    Record<number, AssessmentAnswerOut>
  >({});

  const [example,setExample] = useState<{id:number;lang:string;code:string;message:string}>();
  const [stream,setStream] = useState<MediaStream|null>(null);
  const [recording,setRecording] = useState(false);
  const [spoken,setSpoken] = useState<Transcript|null>(null);
  const [activeQ, setActiveQ] = useState(0);

  const [saving, setSaving] = useState(false);
  // Accepted code that is still being graded, by question. The verdict itself is never sent.
  const [grading, setGrading] = useState<Record<number, Job>>({});
  const [sampleJob, setSampleJob] = useState<Job | null>(null);
  const stops = useRef(new Map<string, () => void>());
  useEffect(() => { const all = stops.current; return () => all.forEach(stop => stop()); }, []);
  const [sampleState, setSampleState] = useState<"running" | "retrying" | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const submittingRef = useRef(false);
  const [timerLeft, setTimerLeft] = useState<number | null>(null);

  // Flatten the attempt's questions (only sections that carry questions).
  const activeSections = useMemo(
    () =>
      (attempt?.sections ?? []).filter((s) => s.questions.length > 0),
    [attempt]
  );

  const flatQuestions = useMemo(() => {
    const out: Array<{
      section: CandidateAssessmentSectionDetailOut;
      question: CandidateAssessmentQuestionOut;
    }> = [];
    for (const section of activeSections) {
      for (const question of section.questions) {
        out.push({ section, question });
      }
    }
    return out;
  }, [activeSections]);

  const currentItem = flatQuestions[activeQ] ?? null;

  // The section of the active question drives the pills + the question map.
  const activeSectionIndex = useMemo(() => {
    if (!currentItem) return 0;
    const idx = activeSections.findIndex(
      (s) => s.id === currentItem.section.id
    );
    return idx === -1 ? 0 : idx;
  }, [currentItem, activeSections]);

  const answeredCount = useMemo(
    () =>
      flatQuestions.filter(({ question }) => {
        if (question.question_type === "mcq") {
          return mcqSelections[question.id] !== undefined;
        }
        return Boolean(
          (codeByQ[question.id] ?? "").trim() || verdictByQ[question.id]
        );
      }).length,
    [flatQuestions, mcqSelections, codeByQ, verdictByQ]
  );

  const totalQuestions = flatQuestions.length;
  const progress =
    totalQuestions > 0 ? (answeredCount / totalQuestions) * 100 : 0;

  // -------------------------------------------------------------------------
  // Data loading
  // -------------------------------------------------------------------------

  const loadList = useCallback(async (): Promise<void> => {
    try {
      const data = await api.get<CandidateAssessmentAssignmentOut[]>(
        "/me/assessments"
      );
      setAssignments(data);
    } catch {
      // Best-effort refresh; the screen still renders from last state.
    }
  }, []);

  useEffect(() => {
    let cancelled = false;

    const init = async (): Promise<void> => {
      setInitError(null);
      try {
        const data = await api.get<CandidateAssessmentAssignmentOut[]>(
          "/me/assessments"
        );
        if (cancelled) return;
        setAssignments(data);
        setView("list");
      } catch (e) {
        if (!cancelled) {
          setInitError(
            errMessage(e, "Failed to load your company assessments")
          );
          setView("list");
        }
      }
    };

    void init();
    return () => {
      cancelled = true;
    };
  }, []);

  // -------------------------------------------------------------------------
  // Attempt restore / drafts
  // -------------------------------------------------------------------------

  const persistMcqDraft = (assessmentId: number, sel: Record<number, number>): void => {
    try {
      localStorage.setItem(drafts.mcq(assessmentId), JSON.stringify({
        attempt: attempt?.attempt_id, selections: sel, baseline: savedSelections,
      }));
    } catch {
      // localStorage unavailable — the server copy is the source of truth.
    }
  };

  const clearDrafts = (attempt_: CandidateAssessmentAttemptOut): void => {
    try {
      localStorage.removeItem(drafts.mcq(attempt_.assessment_id));
      for (const section of attempt_.sections) {
        for (const question of section.questions) {
          if (question.question_type === "coding") {
            localStorage.removeItem(
              drafts.code(attempt_.assessment_id, question.id)
            );
            localStorage.removeItem(
              drafts.lang(attempt_.assessment_id, question.id)
            );
          }
        }
      }
    } catch {
      // ignore
    }
  };

  const followGrading = (question: number, job: Job): void => {
    setGrading(prev => ({ ...prev, [question]: job }));
    if (job.finished) return;
    stops.current.get("q" + question)?.();
    stops.current.set("q" + question, follow(job.id, next => {
      // A newer submission replaced this one. Its own job is followed instead.
      if (next.status !== "cancelled") setGrading(prev => ({ ...prev, [question]: next }));
    }));
  };

  const stopFollowing = (): void => {
    stops.current.forEach(stop => stop());
    stops.current.clear();
    setGrading({});
    setSampleJob(null);
  };

  const restoreAttempt = (data: CandidateAssessmentAttemptOut): void => {
    stopFollowing();
    data.work?.forEach(job => { if (job.question !== null) followGrading(job.question, job); });
    const sel: Record<number, number> = {};
    const savedSel: Record<number, number> = {};
    const verdicts: Record<number, AssessmentAnswerOut> = {};
    // Only what the server has actually stored counts as saved. The API never
    // returns stored code, so coding drafts stay "unsaved" on purpose: marking
    // them saved would make submit skip the save and drop the candidate's work.
    const savedLangs: Record<number, string> = {};
    for (const answer of data.answers) {
      if (answer.selected_option !== null && answer.selected_option !== undefined) {
        sel[answer.question_id] = answer.selected_option;
        savedSel[answer.question_id] = answer.selected_option;
      }
      if (answer.question_type === "interview") verdicts[answer.question_id] = answer;
      if (answer.language) {
        verdicts[answer.question_id] = answer;
        savedLangs[answer.question_id] = answer.language;
      }
    }

    // Local drafts are a resilience net: the backend never returns the stored
    // code, so a re-entered coding editor restores its draft from localStorage.
    // Restore pending edits only when the server answer still matches their baseline.
    try {
      const raw = localStorage.getItem(drafts.mcq(data.assessment_id));
      if (raw) {
        const draft = JSON.parse(raw);
        const choices = draft.selections ?? draft;
        if (draft.attempt === undefined || draft.attempt === data.attempt_id) {
          for (const q of data.sections.flatMap(section => section.questions)) {
            const value = choices[q.id];
            if (q.options && Number.isInteger(value) && value >= 0 && value < q.options.length &&
                sel[q.id] === draft.baseline?.[q.id]) {
              sel[q.id] = value;
            }
          }
        }
      }
    } catch {
      // Corrupt or unavailable draft — ignore.
    }

    const code: Record<number, string> = {};
    const lang: Record<number, string> = {};
    // Same resilience contract for the code drafts: a read failure there used to
    // abort the whole restore, leaving a live attempt unopenable.
    try {
      for (const section of data.sections) {
        for (const question of section.questions) {
          if (question.question_type !== "coding") continue;
          const draftCode = localStorage.getItem(
            drafts.code(data.assessment_id, question.id)
          );
          if (draftCode) code[question.id] = draftCode;
          const draftLang = localStorage.getItem(
            drafts.lang(data.assessment_id, question.id)
          );
          lang[question.id] =
            draftLang ||
            verdicts[question.id]?.language ||
            defaultLang(question);
        }
      }
    } catch {
      // localStorage unavailable — fall back to the server answers below.
    }
    for (const questionId of Object.keys(verdicts).map(Number)) {
      if (lang[questionId] === undefined) {
        lang[questionId] = verdicts[questionId].language ?? "python";
      }
    }

    setMcqSelections(sel);
    setSavedSelections(savedSel);
    setCodeByQ(code);
    setLangByQ(lang);
    setSavedCode({});
    setSavedLang(savedLangs);
    setVerdictByQ(verdicts);
    const pending = data.sections.flatMap(section => section.questions)
      .findIndex(q => sel[q.id] !== savedSel[q.id]);
    setActiveQ(Math.max(0, pending));
    setTimerLeft(null);
    setActionError(null);
  };

  const resetAttemptState = (): void => {
    stopFollowing();
    setSpoken(null);
    setExample(undefined);
    setRecording(false);
    setAttempt(null);
    setMcqSelections({});
    setSavedSelections({});
    setCodeByQ({});
    setLangByQ({});
    setSavedCode({});
    setSavedLang({});
    setVerdictByQ({});
    setActiveQ(0);
    setTimerLeft(null);
  };

  // -------------------------------------------------------------------------
  // Navigation between screens
  // -------------------------------------------------------------------------

  const openInstructions = async (a: CandidateAssessmentAssignmentOut): Promise<void> => {
    setActionError(null);
    setSelected(a);
    setView("instructions");
    try {
      const d = await api.get<CandidateAssessmentAssignmentDetailOut>(
        `/me/assessments/${a.assessment_id}`
      );
      setDetail(d);
      // Trust the freshest row for the Start gate: the company may have
      // published/closed the assessment or the window may have just opened.
      setSelected(d);
    } catch {
      // The list row already carries title/description/instructions; the
      // section pipeline is a nice-to-have, so a failed detail fetch is not
      // fatal.
      setDetail(null);
    }
  };

  const openCompletedAttempt = async (
    a: CandidateAssessmentAssignmentOut
  ): Promise<void> => {
    setBeginning(true);
    setActionError(null);
    setSelected(a);
    try {
      const data = await api.get<CandidateAssessmentAttemptOut>(
        `/me/assessments/${a.assessment_id}/attempt`
      );
      setAttempt(data);
      restoreAttempt(data);
      setView("completed");
    } catch (e) {
      setActionError(
        errMessage(e, "Failed to load your submitted assessment")
      );
    } finally {
      setBeginning(false);
    }
  };

  const beginAttempt = async (a: CandidateAssessmentAssignmentOut): Promise<void> => {
    setBeginning(true);
    setActionError(null);
    try {
      let data: CandidateAssessmentAttemptOut;
      if (a.status === "assigned") {
        try {
          const started = await api.post<CandidateAssessmentStartOut>(
            `/me/assessments/${a.assessment_id}/start`
          );
          // A fresh start has no answers and no submission yet.
          data = { ...started, answers: [], submitted_at: null };
        } catch (e) {
          // A concurrent start won the race: treat as already started.
          if (isExpiredError(e)) {
            data = await api.get<CandidateAssessmentAttemptOut>(
              `/me/assessments/${a.assessment_id}/attempt`
            );
          } else {
            throw e;
          }
        }
        if (data.status === "submitted") {
          // e.g. the window ended at the same instant we started.
          const finalAttempt = await api.get<CandidateAssessmentAttemptOut>(
            `/me/assessments/${data.assessment_id}/attempt`
          );
          setAttempt(finalAttempt);
          restoreAttempt(finalAttempt);
          await loadList();
          setView("completed");
          return;
        }
      } else {
        data = await api.get<CandidateAssessmentAttemptOut>(
          `/me/assessments/${a.assessment_id}/attempt`
        );
        if (data.status === "submitted") {
          setAttempt(data);
          restoreAttempt(data);
          await loadList();
          setView("completed");
          return;
        }
      }
      setAttempt(data);
      restoreAttempt(data);
      setView("active");
    } catch (e) {
      setActionError(errMessage(e, "Failed to open this assessment"));
    } finally {
      setBeginning(false);
    }
  };

  const backToList = async (): Promise<void> => {
    if (view === "active" && attempt) {
      try {
        await saveCurrentAnswer();
      } catch (e) {
        if (!isExpiredError(e)) {
          setActionError(errMessage(e, "Failed to save your answer before leaving"));
          return;
        }
      }
    }
    await loadList();
    resetAttemptState();
    setSelected(null);
    setDetail(null);
    setActionError(null);
    setView("list");
  };

  // -------------------------------------------------------------------------
  // Answer saving + submission
  // -------------------------------------------------------------------------

  const saveCurrentAnswer = async (): Promise<void> => {
    // Adaptive responses become final only through the explicit lock control.
    if (!attempt || attempt.adaptive || !currentItem) return;
    const question = currentItem.question;

    if (question.question_type === "interview") {
      if (recording) throw new Error("Stop recording and wait for transcription first.");
      if (!spoken) return;
      setSaving(true);
      try {
        const answer=await api.post<AssessmentAnswerOut>("/me/assessments/"+attempt.assessment_id+"/voice",{
          question_id:question.id,answer_text:spoken.text,proof:spoken.proof
        });
        setVerdictByQ(prev=>({...prev,[question.id]:answer}));
        setSpoken(null);
      } finally {setSaving(false)}
      return;
    }
    if (question.question_type === "mcq") {
      const selected = mcqSelections[question.id];
      if (selected === undefined) return;
      if (savedSelections[question.id] === selected) return;
      setSaving(true);
      try {
        await api.post<AssessmentAnswerOut>(
          `/me/assessments/${attempt.assessment_id}/answers`,
          {
            question_id: question.id,
            selected_option: selected,
          }
        );
        setSavedSelections((prev) => ({ ...prev, [question.id]: selected }));
      } finally {
        setSaving(false);
      }
      return;
    }

    // Coding: grading runs server-side against the hidden cases.
    const code = codeByQ[question.id] ?? "";
    const lang = langByQ[question.id] ?? defaultLang(question);
    if (!code.trim()) return; // the backend rejects empty code
    if (savedCode[question.id] === code && savedLang[question.id] === lang) {
      return;
    }
    setSaving(true);
    try {
      const { job, result } = await sendCode<AssessmentAnswerOut>(
        `/me/assessments/${attempt.assessment_id}/answers`,
        {
          question_id: question.id,
          language: lang,
          code,
        },
        !!attempt.work
      );
      if (job) followGrading(question.id, job);
      const res = result ?? (job?.answer as AssessmentAnswerOut);
      setSavedCode((prev) => ({ ...prev, [question.id]: code }));
      setSavedLang((prev) => ({ ...prev, [question.id]: lang }));
      setVerdictByQ((prev) => ({ ...prev, [question.id]: res }));
    } finally {
      setSaving(false);
    }
  };

  const goTo = async (index: number): Promise<void> => {
    if (!attempt || saving || submitting || flatQuestions.length === 0) return;
    try {
      await saveCurrentAnswer();
    } catch (e) {
      setActionError(errMessage(e, "Failed to save this answer."));
      return; // keep the user on the current question
    }
    setActiveQ(Math.min(Math.max(0, index), flatQuestions.length - 1));
    setActionError(null);
  };

  const submitTest = async (auto = false): Promise<void> => {
    if (!attempt || submittingRef.current) return;
    if (
      !auto &&
      !window.confirm(
        "Submit your assessment? You will not be able to change your answers after submitting."
      )
    ) {
      return;
    }
    submittingRef.current = true;
    setSubmitting(true);
    setActionError(null);
    try {
      try {
        await saveCurrentAnswer();
      } catch (e) {
        // The deadline may have passed mid-save; the submit call below is
        // authoritative and auto-submits on expiry anyway. An expiry submit
        // must also survive a plain save failure (offline, 5xx, a grading
        // timeout): giving up there would leave the attempt in_progress with
        // the server refusing every later answer, i.e. the candidate's work
        // silently unscored. A manual submit still surfaces the failure.
        if (!auto && !isExpiredError(e)) throw e;
      }
      const res = await api.post<CandidateAssessmentSubmitOut>(
        `/me/assessments/${attempt.assessment_id}/submit`
      );
      clearDrafts(attempt);
      setTimerLeft(0);
      try {
        const finalAttempt = await api.get<CandidateAssessmentAttemptOut>(
          `/me/assessments/${attempt.assessment_id}/attempt`
        );
        setAttempt(finalAttempt);
        restoreAttempt(finalAttempt);
      } catch {
        setAttempt((prev) =>
          prev
            ? { ...prev, status: res.status, submitted_at: res.submitted_at }
            : prev
        );
      }
      await loadList();
      setView("completed");
    } catch (e) {
      if (isExpiredError(e)) {
        // Already submitted from another tab/window: show completion.
        try {
          const finalAttempt = await api.get<CandidateAssessmentAttemptOut>(
            `/me/assessments/${attempt.assessment_id}/attempt`
          );
          setAttempt(finalAttempt);
          restoreAttempt(finalAttempt);
          await loadList();
          setView("completed");
          return;
        } catch {
          // fall through to the error banner
        }
      }
      setActionError(errMessage(e, "Failed to submit the assessment"));
    } finally {
      submittingRef.current = false;
      setSubmitting(false);
    }
  };

  const submitRef = useRef<(auto?: boolean) => Promise<void>>(async () => {});
  submitRef.current = submitTest;

  // Local countdown from the backend-enforced deadline. The deadline comes
  // from the server on every attempt load, so a refresh recalculates it.
  useEffect(() => {
    if (view !== "active" || !attempt?.deadline_at) return;

    let retryAt = 0;
    let delay = 4000;
    const tick = (): void => {
      const deadlineAt = apiTime(attempt.deadline_at);
      if (deadlineAt === null) return;
      const now = Date.now();
      const remaining = Math.max(0, Math.ceil((deadlineAt - now) / 1000));
      setTimerLeft(remaining);
      if (!remaining && !submittingRef.current && now >= retryAt) {
        retryAt = now + delay;
        delay = Math.min(delay * 2, 30000);
        void submitRef.current(true);
      }
    };
    tick();
    const interval = window.setInterval(tick, 1000);
    const reconnect = () => { retryAt = 0; tick(); };
    window.addEventListener("online", reconnect);
    return () => {
      window.clearInterval(interval);
      window.removeEventListener("online", reconnect);
    };
  }, [view, attempt?.deadline_at]);

  // -------------------------------------------------------------------------
  // Question interactions
  // -------------------------------------------------------------------------

  const selectOption = (question: CandidateAssessmentQuestionOut, option: number): void => {
    if (!attempt || saving || submitting) return;
    const next = { ...mcqSelections, [question.id]: option };
    setMcqSelections(next);
    persistMcqDraft(attempt.assessment_id, next);
  };

  const setCodeValue = (question: CandidateAssessmentQuestionOut, value: string): void => {
    if (!attempt || submitting) return;
    setCodeByQ((prev) => {
      const next = { ...prev, [question.id]: value };
      try {
        localStorage.setItem(
          drafts.code(attempt.assessment_id, question.id),
          value
        );
      } catch {
        // ignore
      }
      return next;
    });
  };

  const setLanguage = (question: CandidateAssessmentQuestionOut, lang: string): void => {
    if (!attempt || submitting) return;
    setLangByQ((prev) => {
      const next = { ...prev, [question.id]: lang };
      try {
        localStorage.setItem(
          drafts.lang(attempt.assessment_id, question.id),
          lang
        );
      } catch {
        // ignore
      }
      return next;
    });
  };

  // -------------------------------------------------------------------------
  // Derived state
  // -------------------------------------------------------------------------

  const inProgressAssignments = useMemo(
    () => assignments.filter((a) => a.status === "in_progress"),
    [assignments]
  );

  const pendingAssignments = useMemo(
    () => assignments.filter((a) => a.status === "assigned"),
    [assignments]
  );

  const completedAssignments = useMemo(
    () => assignments.filter((a) => a.status === "submitted"),
    [assignments]
  );

  const flatIndexForSection = (sectionId: number): number => {
    const idx = flatQuestions.findIndex(
      (item) => item.section.id === sectionId
    );
    return idx === -1 ? activeQ : idx;
  };

  const currentSectionQuestions =
    activeSections[activeSectionIndex]?.questions ?? [];

  const isAnsweredQuestion = (question: CandidateAssessmentQuestionOut): boolean => {
    if (question.question_type === "mcq") {
      return mcqSelections[question.id] !== undefined;
    }
    return Boolean((codeByQ[question.id] ?? "").trim() || verdictByQ[question.id]);
  };

  // -------------------------------------------------------------------------
  // Render helpers
  // -------------------------------------------------------------------------

  const ErrorBanner = ({ message }: { message: string }) => (
    <div className="p-4 rounded-lg bg-bad-tint border border-bad/25 text-bad text-sm">
      {message}
    </div>
  );

  const WarnBanner = ({ message }: { message: string }) => (
    <div className="p-4 rounded-lg bg-warn-tint border border-warn/25 text-warn text-sm">
      {message}
    </div>
  );

  const backButton = (label: string) => (
    <button
      onClick={() => void backToList()}
      disabled={!!attempt?.adaptive && (saving || submitting)}
      className="flex items-center gap-2 text-faint hover:text-ink text-sm transition"
    >
      <ArrowLeft size={16} /> {label}
    </button>
  );

  const StatusBadge = ({ a }: { a: CandidateAssessmentAssignmentOut }) => {
    if (a.status === "submitted") return <Tag tone="good">Completed</Tag>;
    if (a.status === "in_progress") return <Tag tone="brand">In progress</Tag>;
    if (isWindowPending(a)) return <Tag tone="warn">Not started</Tag>;
    if (isWindowOver(a)) return <Tag tone="bad">Window closed</Tag>;
    // Published state changes (or the window closes) are reported by the
    // backend; an "Open" badge here would promise a start that gets rejected.
    if (a.unavailable_reason) return <Tag>Unavailable</Tag>;
    return <Tag tone="info">Open</Tag>;
  };

  const SectionTypeChip = ({ sectionType }: { sectionType: SectionType }) => (
    <span className="text-xs px-2.5 py-1 rounded-full bg-brand-tint text-brand-ink">
      {sectionLabel(sectionType)}
    </span>
  );

  // -------------------------------------------------------------------------
  // Screens
  // -------------------------------------------------------------------------

  const row = (a: CandidateAssessmentAssignmentOut, facts: (string | null | false)[], action: ReactNode) => (
    <li key={a.assessment_id} className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 px-5 py-4">
      <div className="min-w-0 flex-1 basis-64">
        <div className="flex flex-wrap items-center gap-2"><h3 className="text-base font-semibold tracking-[-0.01em]">{a.title}</h3><StatusBadge a={a} /></div>
        <p className="mt-0.5 text-sm text-soft">{[a.company_name, ...facts].filter(Boolean).join(" · ")}</p>
      </div>
      {action}
    </li>
  );

  const renderList = () => (
    <div className="max-w-5xl space-y-6 text-ink [overflow-wrap:anywhere]">
      <PageHeader title="Company Assessments" text="Tests that companies set for your applications. Start before the deadline. Your progress is saved as you go." />

      {initError && <ErrorBanner message={initError} />}
      {actionError && <ErrorBanner message={actionError} />}

      {inProgressAssignments.length > 0 && (
        <Panel aria-labelledby="in-progress" className="border-l-4 border-l-sun">
          <PanelHeader id="in-progress" title="In progress" />
          <ul className="divide-y divide-line">{inProgressAssignments.map((a) => {
            const deadline = effectiveDeadlineAt(a);
            return row(a, [!!a.duration_minutes && `${a.duration_minutes} min`, `started ${formatDate(a.started_at)}`, deadline !== null && `deadline ${formatDateTime(deadline)}`],
              <button type="button" className={buttonStyle.primary} onClick={() => void openInstructions(a)}><Play size={16} aria-hidden /> Resume</button>);
          })}</ul>
        </Panel>
      )}

      <Panel aria-labelledby="available">
        <PanelHeader id="available" title="Available for you" />
        {pendingAssignments.length === 0 ? (
          <p className="px-5 pb-5 pt-1 text-sm text-soft">Nothing to do right now. When a company sets a test for you, it appears here and under the bell.</p>
        ) : (
          <ul className="divide-y divide-line">{pendingAssignments.map((a) => {
            const blocked = startBlockedReason(a);
            return row(a, [a.duration_minutes ? `${a.duration_minutes} min` : "Untimed", !!a.starts_at && `opens ${formatDateTime(a.starts_at)}`, !!a.ends_at && `closes ${formatDateTime(a.ends_at)}`],
              <button type="button" className={buttonStyle.primary} disabled={blocked !== null} onClick={() => void openInstructions(a)}>
                {isWindowPending(a) ? "Opens later" : isWindowOver(a) ? "Window closed" : blocked ? "Not Available" : "Start Assessment"}</button>);
          })}</ul>
        )}
      </Panel>

      <Panel aria-labelledby="completed">
        <PanelHeader id="completed" title="Completed" />
        {completedAssignments.length === 0 ? (
          <p className="px-5 pb-5 pt-1 text-sm text-soft">Your submitted assessments will appear here.</p>
        ) : (
          <ul className="divide-y divide-line">{completedAssignments.map((a) => row(a, [`submitted ${formatDate(a.submitted_at)}`],
            <button type="button" className={buttonStyle.secondary} disabled={beginning} onClick={() => void openCompletedAttempt(a)}>
              {beginning ? <Loader2 size={15} aria-hidden className="animate-spin" /> : <FileText size={15} aria-hidden />} View</button>))}</ul>
        )}
      </Panel>
    </div>
  );

  const renderInstructions = () => {
    if (!selected) {
      return (
        <div className="space-y-8">
          <h1 className="text-2xl tracking-[-0.02em] font-semibold">Company Assessments</h1>
          <ErrorBanner message="Could not load this assessment's details." />
        </div>
      );
    }

    const pending = isWindowPending(selected);
    const over = isWindowOver(selected);
    const blocked = startBlockedReason(selected);
    const sections = detail?.sections ?? [];

    return (
      <div className="space-y-8">
        <div className="flex flex-wrap items-center justify-between gap-4">
          {backButton("Back")}
          <StatusBadge a={selected} />
        </div>

        {actionError && <ErrorBanner message={actionError} />}
        {pending && (
          <WarnBanner
            message={`This assessment opens on ${formatDateTime(
              selected.starts_at
            )}. You cannot start it before then.`}
          />
        )}
        {!pending && over && (
          <WarnBanner message="The window for this assessment has closed." />
        )}
        {!pending && !over && blocked && (
          <WarnBanner message={blocked} />
        )}

        <motion.div
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          className="p-6 rounded-xl bg-surface border border-line shadow-panel"
        >
          <p className="text-sm text-faint">{selected.company_name}</p>
          <h1 className="text-2xl tracking-[-0.02em] font-semibold mt-1">
            {selected.title}
          </h1>
          <p className="text-soft text-sm mt-2">
            {selected.duration_minutes
              ? `${selected.duration_minutes} minute limit`
              : "No time limit"}
            {selected.starts_at || selected.ends_at
              ? ` • ${formatDateTime(selected.starts_at)} – ${formatDateTime(
                  selected.ends_at
                )}`
              : ""}
          </p>
        </motion.div>

        {selected.description && (
          <motion.div
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            className="p-6 rounded-xl bg-surface border border-line"
          >
            <h2 className="text-lg font-semibold mb-2">About this assessment</h2>
            <p className="text-soft leading-relaxed">
              {selected.description}
            </p>
          </motion.div>
        )}

        {sections.length > 0 && (
          <motion.div
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            className="p-6 rounded-xl bg-surface border border-line"
          >
            <h2 className="text-lg font-semibold mb-4 flex items-center gap-2">
              <ListChecks size={18} className="text-brand-ink" /> Sections
            </h2>
            <div className="space-y-3">
              {sections.map((section) => (
                <div
                  key={section.id}
                  className="flex flex-wrap items-center justify-between gap-3 p-4 rounded-lg bg-sunken border border-line"
                >
                  <p className="font-medium">{section.title}</p>
                  <SectionTypeChip sectionType={section.section_type} />
                </div>
              ))}
            </div>
          </motion.div>
        )}

        {selected.instructions && (
          <motion.div
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            className="p-6 rounded-xl bg-surface border border-line"
          >
            <h2 className="text-lg font-semibold mb-2 flex items-center gap-2">
              <HelpCircle size={18} className="text-brand-ink" /> Instructions
            </h2>
            <p className="text-soft leading-relaxed whitespace-pre-wrap">
              {selected.instructions}
            </p>
          </motion.div>
        )}

        <div className="p-4 rounded-lg bg-sunken border border-line text-faint text-sm">
          Answers are saved as you go. Correct answers, scores, and results are
          shared by the company after review and are never shown during the
          assessment.
        </div>

        <div className="flex flex-wrap justify-end gap-3">
          {selected.status === "submitted" ? (
            <Button
              onClick={() => void openCompletedAttempt(selected)}
              disabled={beginning}
              className="border border-line-strong bg-surface text-ink hover:bg-sunken"
            >
              {beginning ? (
                <Loader2 size={16} className="animate-spin" />
              ) : (
                <FileText size={16} />
              )}
              View Submission
            </Button>
          ) : selected.status === "in_progress" ? (
            <Button
              onClick={() => void beginAttempt(selected)}
              disabled={beginning}
              className="bg-brand hover:bg-brand-hover text-on-brand"
            >
              {beginning ? (
                <Loader2 size={16} className="animate-spin" />
              ) : (
                <Play size={16} />
              )}
              Continue
            </Button>
          ) : (
            <Button
              onClick={() => void beginAttempt(selected)}
              disabled={beginning || blocked !== null}
              className="bg-brand hover:bg-brand-hover text-on-brand"
            >
              {beginning ? (
                <Loader2 size={16} className="animate-spin" />
              ) : (
                <Play size={16} />
              )}
              {blocked ? "Not Available" : "Start Assessment"}
            </Button>
          )}
        </div>
      </div>
    );
  };

  const renderQuestionMap = () => {
    const sectionQuestions = currentSectionQuestions;
    let start = 0;
    for (let i = 0; i < activeSectionIndex; i++) {
      start += activeSections[i].questions.length;
    }

    return (
      <div className="flex flex-wrap gap-2">
        {sectionQuestions.map((q, index) => {
          const absIndex = start + index;
          const isCurrent = absIndex === activeQ;
          const answered = isAnsweredQuestion(q);
          return (
            <button
              key={q.id}
              type="button"
              onClick={() => void goTo(absIndex)}
              disabled={saving || submitting}
              title={
                answered
                  ? `Question ${index + 1} — answered`
                  : `Question ${index + 1} — unanswered`
              }
              className={`w-9 h-9 rounded-lg border text-xs font-semibold transition flex items-center justify-center ${
                isCurrent
                  ? "bg-brand text-on-brand border-brand ring-2 ring-brand/40"
                  : answered
                  ? "bg-good-tint text-good border-good/25 hover:bg-good-tint"
                  : "bg-sunken text-faint border-line hover:bg-sunken"
              }`}
            >
              {answered ? <Check size={14} /> : index + 1}
            </button>
          );
        })}
      </div>
    );
  };

  const renderCodingQuestion = (question: CandidateAssessmentQuestionOut) => {
    const code = codeByQ[question.id] ?? "";
    const lang = langByQ[question.id] ?? defaultLang(question);
    const langs =
      (question.supported_languages?.filter(
        (l) => CODING_LANGS.includes(l as CodingLang)
      ) as string[]) ?? [...CODING_LANGS];
    const verdict = verdictByQ[question.id];

    return (
      <div className="space-y-6">
        <div>
          <h2 className="text-lg font-semibold flex items-center gap-3 mb-4">
            <Braces size={22} className="text-brand-ink" />
            {question.title || "Coding question"}
          </h2>
          <p className="text-ink leading-relaxed whitespace-pre-wrap">
            {question.question_text}
          </p>
        </div>

        <div className="grid md:grid-cols-2 gap-4">
          {question.input_format && (
            <div className="p-4 rounded-lg bg-sunken border border-line">
              <h3 className="text-xs text-brand-ink mb-1.5 flex items-center gap-1.5">
                <Terminal size={13} /> Input format
              </h3>
              <p className="text-soft text-sm whitespace-pre-wrap">
                {question.input_format}
              </p>
            </div>
          )}
          {question.output_format && (
            <div className="p-4 rounded-lg bg-sunken border border-line">
              <h3 className="text-xs text-brand-ink mb-1.5 flex items-center gap-1.5">
                <ListChecks size={13} /> Output format
              </h3>
              <p className="text-soft text-sm whitespace-pre-wrap">
                {question.output_format}
              </p>
            </div>
          )}
        </div>

        {question.constraints && (
          <div className="p-4 rounded-lg bg-warn-tint border border-warn/25">
            <h3 className="text-xs text-warn mb-1.5 flex items-center gap-1.5">
              <Lightbulb size={13} /> Constraints
            </h3>
            <p className="text-soft text-sm whitespace-pre-wrap">
              {question.constraints}
            </p>
          </div>
        )}

        {question.sample_cases && question.sample_cases.length > 0 && (
          <div className="space-y-3">
            <h3 className="text-sm font-semibold text-ink">
              Sample test cases
            </h3>
            {question.sample_cases.map((sc, i) => (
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
        )}

        <div className="p-6 rounded-xl bg-surface border border-line">
          <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
            <h3 className="text-base font-semibold flex items-center gap-2">
              <Cpu size={17} className="text-brand-ink" /> Your solution
            </h3>
            <label htmlFor="coding-language" className="text-xs text-faint">Language</label>
            <select
              id="coding-language"
              value={lang}
              onChange={(e) => setLanguage(question, e.target.value)}
              disabled={saving || submitting}
              className="bg-sunken border border-line-strong text-ink text-sm rounded-lg px-3 py-2 focus:outline-none focus:ring-2 focus:ring-brand/40"
            >
              {langs.map((l) => (
                <option key={l} value={l} className="bg-surface">
                  {LANG_LABELS[l as CodingLang]}
                </option>
              ))}
            </select>
          </div>

          <textarea
            value={code}
            onChange={(e) => setCodeValue(question, e.target.value)}
            disabled={saving || submitting}
            spellCheck={false}
            placeholder={`Write your ${LANG_LABELS[lang as CodingLang]} solution here. Read the input from stdin and write the answer to stdout.`}
            className="w-full h-64 rounded-lg bg-sunken border border-line p-4 font-mono text-sm text-ink focus:outline-none focus:ring-2 focus:ring-brand/40 disabled:opacity-60 resize-y"
          />

          <div className="flex flex-wrap items-center gap-3 mt-4">
            {!!question.sample_cases?.length && <Button variant="outline" disabled={!code.trim() || saving || submitting}
              onClick={async()=>{
                if(!attempt)return;
                setSaving(true);
                setActionError(null);
                setExample(undefined);
                setSampleState("running");
                const session = useAuthStore.getState().token;
                const run = async () => {
                  const { job, result } = await sendCode<{examples:string[]}>("/me/assessments/"+attempt.assessment_id+"/samples",
                    {question_id:question.id,language:lang,code});
                  if (!job) return result!;
                  setSampleJob(job);
                  const last = await new Promise<Job>(done => {
                    const stop = follow(job.id, next => { setSampleJob(next); if (next.finished) done(next); });
                    stops.current.set("sample", () => { stop(); done({...job,status:"cancelled",finished:true}); });
                  });
                  setSampleJob(null);
                  if (last.status === "cancelled") return {examples:[]};
                  if (last.status !== "succeeded") throw new Error(last.message);
                  return last.result as {examples:string[]};
                };
                try {
                  // Samples have no database side effects. Never replay grades or submissions here.
                  const result = await run().catch(async error => {
                    if (!(error instanceof NetworkError) || !navigator.onLine) throw error;
                    setSampleState("retrying");
                    await new Promise(resolve => setTimeout(resolve, 1000));
                    if (!session || session !== useAuthStore.getState().token || submittingRef.current) throw error;
                    return run();
                  });
                  if (result.examples.length) setExample({id:question.id,lang,code,message:result.examples.map((s,i)=>"Example "+(i+1)+" - "+s.replace(/_/g," ")).join(", ")});
                } catch(err){setActionError(errMessage(err,"Example run failed."))}
                finally{setSampleState(null);setSaving(false)}
              }}>
                {sampleState && <Loader2 size={16} className="animate-spin" />}
                {sampleState === "retrying" ? "Retrying examples..." : sampleState ? "Running examples..." : "Run examples"}
              </Button>}
            {example?.id===question.id && example.lang===lang && example.code===code && <p role="status">{example.message}</p>}
            <Button
              onClick={() => {
                void saveCurrentAnswer().catch((e) =>
                  setActionError(
                    errMessage(e, "Failed to save and grade your code")
                  )
                );
              }}
              disabled={saving || submitting}
              className="bg-brand hover:bg-brand-hover text-on-brand"
            >
              {saving && !sampleState ? (
                <Loader2 size={16} className="animate-spin" />
              ) : (
                <Play size={16} />
              )}
              {saving && !sampleState ? "Saving..." : "Save & Grade"}
            </Button>
            <span className="text-xs text-faint">
              Saving stores your code and grades it in the background. You can
              save a better answer before the timer ends. The last one counts.
            </span>
          </div>

          {sampleJob && <JobStatus job={sampleJob} onCancel={() => void cancelJob(sampleJob.id).catch(() => undefined)} />}
          {grading[question.id] && savedCode[question.id] === code && <JobStatus job={grading[question.id]} />}

          {verdict && (
            <p role="status" className="mt-5 text-sm text-soft">
              {savedCode[question.id] === code && savedLang[question.id] === lang
                ? "Answer saved. Results will be shared by the company after review."
                : !code.trim()
                  ? "Your previous submission is still saved. Enter code to replace it."
                  : savedCode[question.id] === undefined
                    ? "A previous answer is saved. Review the restored draft before submitting."
                    : "Unsaved changes. Save and grade again to update your answer."}
            </p>
          )}
        </div>
      </div>
    );
  };

  const renderActive = () => {
    if (!attempt) {
      return (
        <div className="space-y-8">
          <h1 className="text-2xl tracking-[-0.02em] font-semibold">{selected?.title || "Assessment"}</h1>
          <ErrorBanner message="Could not load the current assessment." />
        </div>
      );
    }

    if (totalQuestions === 0) {
      return (
        <div className="space-y-8">
          <div className="flex flex-wrap items-center justify-between gap-4">
            {backButton("Back")}
            <span className="flex items-center gap-2 text-xs px-3 py-1.5 rounded-full border bg-sunken border-line text-soft">
              <Clock size={13} className="text-warn" />
              {timerLeft != null ? formatTime(timerLeft) : "—"}
            </span>
          </div>
          <div className="p-6 rounded-xl bg-surface border border-line">
            <h2 className="text-lg font-semibold mb-2">{attempt.title}</h2>
            <p className="text-faint">
              This assessment currently has no questions. Submit to mark it
              complete.
            </p>
          </div>
          <div className="flex flex-wrap justify-end">
            <Button
              onClick={() => void submitTest(false)}
              disabled={submitting}
              className="bg-brand hover:bg-brand-hover text-on-brand"
            >
              {submitting ? (
                <Loader2 size={16} className="animate-spin" />
              ) : (
                <Send size={15} />
              )}
              Submit Assessment
            </Button>
          </div>
        </div>
      );
    }

    const adaptive = attempt.adaptive;
    const question = currentItem?.question ?? null;
    const lockAnswer = async () => {
      if (!question || saving || submitting) return;
      setActionError(null);
      setSaving(true);
      try {
        await api.post("/me/assessments/"+attempt.assessment_id+"/answers", {
          question_id:question.id, selected_option:mcqSelections[question.id]
        });
        const next = await api.get<CandidateAssessmentAttemptOut>("/me/assessments/"+attempt.assessment_id+"/attempt");
        clearDrafts(attempt);
        setAttempt(next);
        restoreAttempt(next);
        if (next.status==="submitted") {
          setView("completed");
          await loadList();
        }
      } catch(e) {
        setActionError(errMessage(e,"Unable to confirm this answer.")+" Reopen the assessment to check saved progress.");
      } finally {setSaving(false)}
    };
    const timerDanger =
      timerLeft != null && timerLeft <= 60 && !submitting && !saving;

    return (
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          {backButton("Back")}
          <span
            className={`flex items-center gap-2 text-xs px-3 py-1.5 rounded-full border ${
              timerDanger
                ? "bg-bad-tint border-bad/25 text-bad"
                : "bg-sunken border-line text-soft"
            }`}
          >
            <Clock size={13} className="text-warn" />
            {timerLeft != null ? formatTime(timerLeft) : "—"}
            {submitting ? (
              <Loader2 size={13} className="animate-spin" />
            ) : null}
          </span>
        </div>

        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <h1 className="text-2xl tracking-[-0.02em] font-semibold">{attempt.title}</h1>
            <p className="text-faint mt-1">
              {attempt.company_name}
              {attempt.duration_minutes
                ? ` • ${attempt.duration_minutes} minute limit`
                : ""}
              {attempt.deadline_at
                ? ` • ends ${formatDateTime(attempt.deadline_at)}`
                : ""}
            </p>
          </div>
          {adaptive ? <span>Adaptive · Question {adaptive.position} of up to {adaptive.limit}</span> :
          <span className="text-sm text-soft">
            <span className="text-ink font-semibold">{answeredCount}</span> of{" "}
            {totalQuestions} answered
          </span>}
        </div>

        {/* Progress bar */}
        {adaptive ? <p className="rounded-lg bg-brand-tint p-4">Each answer locks when you continue. The next question depends on previous responses. The test submits automatically at the configured stopping point or deadline.</p> : <div>
          <div className="flex items-center justify-between text-xs text-faint mb-1.5">
            <span>Your progress</span>
            <span>{Math.round(progress)}%</span>
          </div>
          <div className="h-2.5 w-full bg-sunken rounded-full overflow-hidden">
            <motion.div
              className="h-2.5 rounded-full bg-brand"
              initial={{ width: 0 }}
              animate={{ width: `${progress}%` }}
              transition={{ duration: 0.5 }}
            />
          </div>
        </div>}

        {actionError && <ErrorBanner message={actionError} />}

        {timerDanger && !submitting && (
          <WarnBanner message="Less than a minute left — your answers will be auto-submitted when the timer runs out." />
        )}

        {!adaptive && <>
        {/* Section pills */}
        <div className="flex flex-wrap gap-2">
          {activeSections.map((section, index) => {
            const sectionAnswered = section.questions.filter((q) =>
              isAnsweredQuestion(q)
            ).length;
            const isActive = index === activeSectionIndex;
            return (
              <button
                key={section.id}
                type="button"
                onClick={() => {
                  void goTo(flatIndexForSection(section.id));
                }}
                disabled={saving || submitting}
                className={`flex items-center gap-2 px-4 py-2 rounded-lg border text-sm transition ${
                  isActive
                    ? "bg-brand-tint border-brand/30 text-ink"
                    : "bg-surface border-line text-soft hover:bg-sunken"
                }`}
              >
                <span className="text-xs text-brand-ink">
                  {sectionLabel(section.section_type)}
                </span>
                {section.title}
                <span className="text-xs text-faint">
                  {sectionAnswered}/{section.questions.length}
                </span>
              </button>
            );
          })}
        </div>

        {/* Question map for the current section */}
        <div className="p-4 rounded-lg bg-sunken border border-line space-y-2">
          <p className="text-xs text-faint">
            Jump to question
          </p>
          {renderQuestionMap()}
        </div></>}

        {question && (
          <motion.div
            key={`${currentItem?.section.id}-${question.id}`}
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
          >
            {question.question_type === "interview" ? (
              <section className="space-y-4 rounded-xl border border-line bg-surface p-5">
                <h2 className="text-lg font-medium">{question.question_text}</h2>
                {verdictByQ[question.id] && <p>Answer saved. Record again to replace it.</p>}
                <InterviewCamera onStream={setStream}/>
                <VideoAnswerRecorder localOnly stream={stream} enabled={!saving && !submitting}
                  endpoint={"/me/assessments/"+attempt.assessment_id+"/questions/"+question.id+"/transcribe"}
                  onBusy={setRecording} onText={setSpoken}/>
                <Button disabled={recording || !spoken || saving || submitting}
                  onClick={()=>void saveCurrentAnswer().catch(e=>setActionError(errMessage(e,"Unable to save response.")))}>
                  {saving?"Saving...":"Save spoken answer"}
                </Button>
              </section>
            ) : question.question_type === "coding" ? (
              <div className="p-6 rounded-xl bg-surface border border-line">
                {renderCodingQuestion(question)}
              </div>
            ) : (
              <McqQuestionCard
                questionText={question.question_text}
                options={question.options ?? []}
                selectedOption={mcqSelections[question.id]}
                categoryLabel={question.category ?? undefined}
                disabled={submitting || saving}
                onSelect={(optionIndex) => selectOption(question, optionIndex)}
              />
            )}
          </motion.div>
        )}

        {adaptive ? <Button onClick={()=>void lockAnswer()}
          disabled={saving || submitting || timerLeft===0 || !question || mcqSelections[question.id]===undefined}
          className="w-full bg-brand text-on-brand">
          {saving?"Saving…":adaptive.position===adaptive.limit?"Lock answer and submit":"Lock answer and continue"}
        </Button> : <>
        {/* Navigation */}
        <div className="flex flex-wrap items-center justify-between gap-4">
          <Button
            variant="outline"
            onClick={() => void goTo(activeQ - 1)}
            disabled={activeQ === 0 || saving || submitting}
            className="border-line-strong text-soft hover:bg-sunken"
          >
            <ChevronLeft size={16} />
            Previous
          </Button>

          <div className="text-sm text-faint">
            Question {activeQ + 1} of {totalQuestions}
          </div>

          <div className="flex items-center gap-2">
            {activeQ < totalQuestions - 1 ? (
              <Button
                onClick={() => void goTo(activeQ + 1)}
                disabled={saving || submitting}
                className="border border-line-strong bg-surface text-ink hover:bg-sunken"
              >
                Next
                <ChevronRight size={16} />
              </Button>
            ) : null}
            <Button
              onClick={() => void submitTest(false)}
              disabled={recording || submitting || saving || timerLeft === 0}
              className="bg-brand hover:bg-brand-hover text-on-brand"
            >
              {submitting ? (
                <>
                  <Loader2 size={16} className="animate-spin" /> Submitting...
                </>
              ) : (
                <>
                  <Send size={15} /> Submit Assessment
                </>
              )}
            </Button>
          </div>
        </div></>}
      </div>
    );
  };

  const renderCompleted = () => {
    const title = selected?.title ?? attempt?.title ?? "Assessment";
    const company = selected?.company_name ?? attempt?.company_name ?? "";
    const submittedAt = attempt?.submitted_at ?? selected?.submitted_at ?? null;

    return (
      <div className="space-y-8">
        <div className="flex flex-wrap items-center justify-between gap-4">
          {backButton("Back")}
          <Button
            onClick={() => void backToList()}
            className="bg-brand hover:bg-brand-hover text-on-brand"
          >
            <RotateCcw size={16} /> Back to Assessments
          </Button>
        </div>

        <div className="p-6 rounded-xl bg-surface border border-line space-y-4">
          <h1 className="text-2xl tracking-[-0.02em] font-semibold flex items-center gap-3">
            <Trophy size={24} className="text-warn" /> Assessment Submitted
          </h1>
          <p className="text-soft">
            {title} · {company}
          </p>
          <p className="text-faint text-sm">
            Submitted {formatDate(submittedAt)}
          </p>
          <div className="p-4 rounded-lg bg-good-tint border border-good/25 text-good text-sm">
            Your submission has been recorded. The company will review it and
            share any next steps. Detailed scores remain private.
          </div>
          {Object.values(grading).some(job => !job.finished) && <p role="status" className="flex items-center gap-3 text-sm text-soft">
            <Loader2 size={16} className="shrink-0 animate-spin motion-reduce:animate-none" aria-hidden />
            Your last code is still being graded. Nothing is missing, and you can leave this page.
          </p>}
          {Object.values(grading).some(job => job.finished && job.status !== "succeeded") && <p role="status" className="text-sm text-warn">
            A system fault stopped the grading of an answer. The answer is saved, does not count against you and will be reviewed.
          </p>}
          {(attempt || selected) && !Object.values(grading).some(job => job.finished ? job.status !== "succeeded" : true) && <Feedback key={(attempt || selected)!.assessment_id} id={(attempt || selected)!.assessment_id}/>}
        </div>

        {actionError && <ErrorBanner message={actionError} />}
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
        Loading your company assessments...
      </div>
    );
  }

  switch (view) {
    case "instructions":
      return renderInstructions();
    case "active":
      return renderActive();
    case "completed":
      return renderCompleted();
    case "list":
    default:
      return renderList();
  }
}