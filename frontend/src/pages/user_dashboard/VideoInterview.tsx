import { wantedResult } from "./practice/data";
import { apiDate } from "@/lib/datetime";
import { Link, useSearchParams } from "react-router-dom";
import Setup from "./interview/Setup";
import { subject, type Choice, type Focus, type InterviewType } from "./interview/choices";
import VideoAnswerRecorder, { type Transcript } from "./VideoAnswerRecorder";
import { useCallback, useEffect, useRef, useState } from "react";
import { motion } from "framer-motion";
import {
  ArrowLeft,
  BookOpen,
  Camera,
  CameraOff,
  CheckCircle2,
  ChevronDown,
  Clock,
  History,
  Loader2,
  Mic,
  MicOff,
  Play,
  RotateCcw,
  Send,
  Sparkles,
  Trophy,
  Video,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { api } from "../../lib/api";

// ---------------------------------------------------------------------------
// Backend response shapes (mirror backend/app/schemas.py)
// ---------------------------------------------------------------------------

type VideoInterviewStatus = "in_progress" | "completed";

interface CategoryScoreOut {
  category: string;
  score: number;
  comment: string;
}

interface ChunkSource {
  chunk_id: number;
  chunk_index: number;
  section: string | null;
  score: number | null;
  content: string;
}

interface VideoInterviewQuestionOut {
  id: number;
  question_index: number;
  category: string;
  question_text: string;
  generated_by: "llm" | "fallback";
  notice: string | null;
  sources: ChunkSource[];
}

interface EvaluationOut {
  expected_answer?: string | null;
  score: number;
  correctness: string;
  strengths: string[];
  weaknesses: string[];
  missing_points: string[];
  feedback: string;
  generated_by: "llm" | "fallback";
  notice: string | null;
}

interface AnsweredVideoQuestionOut {
  question: VideoInterviewQuestionOut;
  answer: string;
  evaluation: EvaluationOut;
}

interface VideoInterviewListOut {
  id: number;
  application_id: number | null;
  focus?: Focus | null;
  interview_type: InterviewType;
  job_title: string | null;
  company_name: string | null;
  status: VideoInterviewStatus;
  camera_enabled: boolean;
  microphone_enabled: boolean;
  overall_score: number | null;
  started_at: string;
  ended_at: string | null;
  created_at: string;
  updated_at: string;
}

interface VideoInterviewDetailOut extends VideoInterviewListOut {
  user_id: number;
  max_questions: number;
  answered_count: number;
  current_question: VideoInterviewQuestionOut | null;
  answered: AnsweredVideoQuestionOut[];
  category_scores: CategoryScoreOut[];
  strengths: string[];
  weaknesses: string[];
  recommended_topics: string[];
  summary: string;
  report_generated_by: "llm" | "fallback";
  report_notice: string | null;
}

/** Reports of the audio-only interviews taken before both kinds were merged. */
interface AudioInterview {
  id: number;
  interview_type: InterviewType;
  job_title: string | null;
  company_name: string | null;
  status: VideoInterviewStatus;
  overall_score: number | null;
  started_at: string;
  completed_at: string | null;
}

type PastInterview = VideoInterviewListOut & { audio?: boolean };

interface VideoInterviewAnswerResponse {
  session: VideoInterviewDetailOut;
  evaluation: EvaluationOut;
  next_question: VideoInterviewQuestionOut | null;
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function stopTracks(stream: MediaStream | null): void {
  if (!stream) return;
  stream.getTracks().forEach((t) => t.stop());
}

function errMessage(e: unknown, fallback: string): string {
  return e instanceof Error ? e.message : fallback;
}

function mediaErr(e: unknown): string {
  if (e && typeof e === "object" && "name" in e) {
    const name = (e as DOMException).name;
    if (name === "NotAllowedError" || name === "SecurityError") {
      return "Camera/mic access is blocked. Allow permissions for this site and retry.";
    }
    if (name === "NotFoundError") return "No camera or microphone found.";
  }
  return errMessage(e, "Could not access your camera or microphone.");
}

/** Saved reports can carry an older technical note. Show only what helps the candidate. */
function note(text: string | null | undefined): string {
  return (text ?? "").split(/(?<=\.)\s+/).filter((s) => !/gemini/i.test(s)).join(" ");
}

function elapsed(sec: number): string {
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return m + ":" + String(s).padStart(2, "0");
}

function formatDate(iso: string | null): string {
  if (!iso) return "—";
  return apiDate(iso).toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

function scoreColor(score: number): string {
  if (score >= 8) return "text-good";
  if (score >= 5) return "text-warn";
  return "text-bad";
}

function scoreFill(score: number): string {
  if (score >= 8) return "var(--rc-good)";
  if (score >= 5) return "var(--rc-warn)";
  return "var(--rc-bad)";
}

const CATEGORY_LABELS: Record<string, string> = {
  technical: "Technical",
  project_experience: "Project Experience",
  problem_solving: "Problem Solving",
  behavioral: "Behavioral",
  communication: "Communication",
  work_experience: "Work Experience",
  motivation: "Motivation",
};

function categoryLabel(category: string): string {
  return CATEGORY_LABELS[category] ?? category.replace(/_/g, " ");
}

const TYPE_LABELS: Record<InterviewType, string> = {
  technical: "Technical",
  hr: "HR",
};

function typeLabel(interviewType: InterviewType): string {
  return TYPE_LABELS[interviewType] ?? "Technical";
}

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------

type View = "loading" | "home" | "room" | "report";

export default function VideoInterview() {
  const [params] = useSearchParams();
  const round = params.get("type") === "hr" ? "hr" : "technical";
  return <VideoRound key={round} round={round} />;
}

function VideoRound({ round }: { round: InterviewType }) {
  const [recordingBusy, setRecordingBusy] = useState(false);
  const mounted = useRef(true);
  const questionRef = useRef<HTMLHeadingElement>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const [stream, setStream] = useState<MediaStream | null>(null);
  const [cameraLost, setCameraLost] = useState(false);
  const [cameraOn, setCameraOn] = useState(true);
  const [micOn, setMicOn] = useState(true);
  const [view, setView] = useState<View>("loading");

  const [sessions, setSessions] = useState<VideoInterviewListOut[]>([]);
  const [audio, setAudio] = useState<AudioInterview[]>([]);
  const [active, setActive] = useState<VideoInterviewDetailOut | null>(null);
  const [reportDetail, setReportDetail] =
    useState<VideoInterviewDetailOut | null>(null);
  const [initError, setInitError] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const [discardingId, setDiscardingId] = useState<number | null>(null);
  const [resumingId, setResumingId] = useState<number | null>(null);
  const [reportLoadingId, setReportLoadingId] = useState<string | null>(null);
  const [ending, setEnding] = useState(false);

  const [answer, setAnswer] = useState<Transcript | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [evaluation, setEvaluation] = useState<EvaluationOut | null>(null);

  const [now, setNow] = useState<number>(Date.now());

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      stopTracks(streamRef.current);
    };
  }, []);

  // -------------------------------------------------------------------------
  // Media helpers
  // -------------------------------------------------------------------------

  const requestStream = useCallback(async (): Promise<MediaStream> => {
    if (!navigator.mediaDevices?.getUserMedia) throw new Error("Use HTTPS or localhost for camera access.");
    return navigator.mediaDevices.getUserMedia({
      video: { facingMode: "user", width: { ideal: 640 }, height: { ideal: 480 }, frameRate: { ideal: 24 } },
      audio: true,
    });
  }, []);

  const attachStream = useCallback(async (s: MediaStream): Promise<void> => {
    if (!mounted.current) { stopTracks(s); return; }
    if (streamRef.current !== s) stopTracks(streamRef.current);
    streamRef.current = s;
    setStream(s);
    setCameraLost(s.getVideoTracks().every((t) => t.readyState === "ended"));
    s.getVideoTracks().forEach((t) => {
      // Fires only when the device goes away, not when this page stops it.
      t.onended = () => { if (streamRef.current === s) setCameraLost(true); };
    });
    if (videoRef.current) {
      videoRef.current.srcObject = s;
      await videoRef.current.play().catch(() => undefined);
    }
  }, []);

  const detachStream = useCallback((): void => {
    stopTracks(streamRef.current);
    streamRef.current = null;
    setStream(null);
    if (videoRef.current) videoRef.current.srcObject = null;
  }, []);

  const applyState = useCallback((s: MediaStream, cam: boolean, mic: boolean) => {
    s.getVideoTracks().forEach((t) => {
      t.enabled = cam;
    });
    s.getAudioTracks().forEach((t) => {
      t.enabled = mic;
    });
  }, []);

  // The <video> element only mounts once the room view renders (or when the
  // camera is toggled back on), which can be *after* the stream was captured —
  // e.g. attachStream() runs while the home view is still mounted on a fresh
  // start. Re-attach the live stream to the element whenever it (re)mounts so
  // the preview never stays black even though the camera is actually on.
  useEffect(() => {
    const video = videoRef.current;
    const s = streamRef.current;
    if (!video || !s) return;
    if (video.srcObject !== s) video.srcObject = s;
    void video.play().catch(() => undefined);
  }, [stream, cameraOn, view]);

  // -------------------------------------------------------------------------
  // Data loading
  // -------------------------------------------------------------------------

  const enterRoom = useCallback(
    async (session: VideoInterviewDetailOut): Promise<void> => {
      setActive(session);
      setCameraOn(session.camera_enabled);
      setMicOn(session.microphone_enabled);
      setAnswer(null);
      setEvaluation(null);
      setErr(null);
      setNow(Date.now());
      setView("room");
      try {
        const s = await requestStream();
        await attachStream(s);
        applyState(s, session.camera_enabled, session.microphone_enabled);
      } catch (e) {
        setErr(mediaErr(e));
      }
    },
    [requestStream, attachStream, applyState]
  );

  // Resume explicitly so revisiting the page does not activate the camera.
  useEffect(() => {
    let cancelled = false;

    const init = async (): Promise<void> => {
      setInitError(null);
      try {
        const [sessionsData, audioData] = await Promise.all([
          api.get<VideoInterviewListOut[]>("/video-interviews"),
          // Only old reports, so the page still works without them.
          api.get<AudioInterview[]>("/mock-interviews").catch(() => []),
        ]);
        if (cancelled) return;
        setSessions(sessionsData);
        setAudio(audioData);

        setView("home");
      } catch (e) {
        if (!cancelled) {
          setInitError(errMessage(e, "Failed to load video interview data"));
          setView("home");
        }
      }
    };

    void init();
    return () => {
      cancelled = true;
    };
  }, [enterRoom]);

  // -------------------------------------------------------------------------
  // Actions
  // -------------------------------------------------------------------------

  const startInterview = async (choice: Choice): Promise<void> => {
    setStarting(true);
    setErr(null);
    let acquired: MediaStream | null = null;
    try {
      // Grab the device streams first (the click is a user gesture, so the
      // permission prompt is allowed) and report the live state on creation.
      try {
        acquired = await requestStream();
        if (!mounted.current) { stopTracks(acquired); return; }
        streamRef.current = acquired;
      } catch (error) {
        setErr(mediaErr(error));
      }
      // A brand-new session always starts with the camera and microphone on,
      // regardless of whatever the previous room's toggles were left at.
      const created = await api.post<VideoInterviewDetailOut>(
        "/video-interviews",
        {
          ...choice,
          interview_type: round,
          camera_enabled: true,
          microphone_enabled: true,
        }
      );
      if (!mounted.current) { stopTracks(acquired); return; }
      setActive(created);
      setCameraOn(true);
      setMicOn(true);
      setAnswer(null);
      setEvaluation(null);
      setSessions((prev) => [created, ...prev.filter((s) => s.id !== created.id)]);
      if (acquired) {
        await attachStream(acquired);
        applyState(acquired, created.camera_enabled, created.microphone_enabled);
      }
      setNow(Date.now());
      setView("room");
    } catch (e) {
      if (acquired) { stopTracks(acquired); detachStream(); }
      setErr(errMessage(e, "The interview could not be started. Try again."));
      window.scrollTo(0, 0);
    } finally {
      setStarting(false);
    }
  };

  const discardInterview = async (id: number): Promise<void> => {
    if (!window.confirm("Discard this unfinished interview? Its questions and answers will be deleted.")) return;
    setDiscardingId(id);
    setErr(null);
    try {
      await api.del<void>(`/video-interviews/${id}`);
      setSessions((prev) => prev.filter((s) => s.id !== id));
    } catch (e) {
      setErr(errMessage(e, "The interview could not be discarded"));
    } finally {
      setDiscardingId(null);
    }
  };

  const resumeInterview = async (id: number): Promise<void> => {
    setResumingId(id);
    setErr(null);
    try {
      const data = await api.get<VideoInterviewDetailOut>(
        `/video-interviews/${id}`
      );
      await enterRoom(data);
    } catch (e) {
      setErr(errMessage(e, "Failed to resume the video interview"));
    } finally {
      setResumingId(null);
    }
  };

  const viewReport = async (past: PastInterview): Promise<void> => {
    setReportLoadingId((past.audio ? "a" : "v") + past.id);
    setErr(null);
    try {
      if (past.audio) {
        const { report, ...data } = await api.get<
          VideoInterviewDetailOut & {
            report:
              | (Pick<
                  VideoInterviewDetailOut,
                  "overall_score" | "category_scores" | "strengths" | "weaknesses" | "recommended_topics" | "summary"
                > & { generated_by: "llm" | "fallback"; notice: string | null })
              | null;
          }
        >(`/mock-interviews/${past.id}`);
        setReportDetail({
          ...data,
          overall_score: report?.overall_score ?? null,
          category_scores: report?.category_scores ?? [],
          strengths: report?.strengths ?? [],
          weaknesses: report?.weaknesses ?? [],
          recommended_topics: report?.recommended_topics ?? [],
          summary: report?.summary ?? "",
          report_generated_by: report?.generated_by ?? "fallback",
          report_notice: report?.notice ?? null,
        });
      } else {
        setReportDetail(
          await api.get<VideoInterviewDetailOut>(`/video-interviews/${past.id}`)
        );
      }
      setView("report");
    } catch (e) {
      setErr(errMessage(e, "Failed to load the interview report"));
    } finally {
      setReportLoadingId(null);
    }
  };

  // A link from Mock Practice opens one report. It is asked for once, so going back shows the list.
  const linked = useRef(false);
  useEffect(() => {
    if (view !== "home" || linked.current) return;
    linked.current = true;
    const wanted = wantedResult(), spoken = window.location.search.includes("kind=audio");
    const past = (spoken ? audio.map((a) => ({ ...a, audio: true }) as unknown as PastInterview) : sessions).find((s) => s.id === wanted && s.status === "completed");
    if (past) void viewReport(past);
  });

  const backToHome = (): void => {
    setReportDetail(null);
    setActive(null);
    setAnswer(null);
    setEvaluation(null);
    setView("home");
  };

  const submitAnswer = async (): Promise<void> => {
    const current = active?.current_question;
    const text = answer?.text.trim() ?? "";
    if (!active || !current || submitting || text.length === 0) return;
    setSubmitting(true);
    setErr(null);
    try {
      const res = await api.post<VideoInterviewAnswerResponse>(
        `/video-interviews/${active.id}/answer`,
        { answer_text: text, question_id: current.id, proof: answer?.proof }
      );
      setEvaluation(res.evaluation);
      setAnswer(null);
      if (res.session.status === "completed") {
        detachStream();
        setActive(null);
        setReportDetail(res.session);
        setView("report");
        window.scrollTo(0, 0);
      } else {
        setActive(res.session);
        requestAnimationFrame(() => questionRef.current?.scrollIntoView({ block: "center" }));
      }
      setSessions((prev) =>
        prev.map((s) => (s.id === res.session.id ? res.session : s))
      );
    } catch (e) {
      setErr(errMessage(e, "Failed to submit your answer"));
    } finally {
      setSubmitting(false);
    }
  };

  const endInterview = async (): Promise<void> => {
    if (!active || ending || submitting || recordingBusy) return;
    if (active.current_question && !window.confirm("End early? Only submitted answers will count. Any unsent recording or draft will be discarded.")) return;
    setEnding(true);
    setErr(null);
    const sessionId = active.id;
    try {
      const ended = await api.post<VideoInterviewDetailOut>(
        `/video-interviews/${sessionId}/end`
      );
      detachStream();
      setActive(null);
      setAnswer(null);
      setEvaluation(null);
      setSessions((prev) => [ended, ...prev.filter((s) => s.id !== ended.id)]);
      setReportDetail(ended);
      setView("report");
    } catch (e) {
      setErr(
        errMessage(e, "Failed to end the interview. The session is still live.")
      );
    } finally {
      setEnding(false);
    }
  };

  const syncDeviceState = useCallback(
    async (cam: boolean, mic: boolean): Promise<void> => {
      if (!active) return;
      try {
        const upd = await api.post<VideoInterviewDetailOut>(
          `/video-interviews/${active.id}/device-state`,
          { camera_enabled: cam, microphone_enabled: mic }
        );
        setActive((prev) => prev?.id === upd.id ? { ...prev, camera_enabled: cam, microphone_enabled: mic } : prev);
        setSessions((prev) =>
          prev.map((s) => (s.id === upd.id ? upd : s))
        );
      } catch (e) {
        setErr(errMessage(e, "Could not sync your camera/mic state."));
      }
    },
    [active]
  );

  const toggleMic = useCallback(() => {
    const s = streamRef.current;
    if (!s || !active) return;
    const next = !micOn;
    s.getAudioTracks().forEach((t) => {
      t.enabled = next;
    });
    setMicOn(next);
    void syncDeviceState(cameraOn, next);
  }, [micOn, cameraOn, active, syncDeviceState]);

  const toggleCam = useCallback(() => {
    const s = streamRef.current;
    if (!s || !active) return;
    const next = !cameraOn;
    s.getVideoTracks().forEach((t) => {
      t.enabled = next;
    });
    setCameraOn(next);
    void syncDeviceState(next, micOn);
  }, [cameraOn, micOn, active, syncDeviceState]);

  // Explicit camera/mic request re-armed behind a real user gesture. Used
  // when the room opens without a live stream — after a permission denial, or
  // when resuming from a page refresh where getUserMedia() ran without a user
  // gesture and browsers refused it — so the interview is never stuck with no
  // way to re-enable the devices.
  const enableCamera = useCallback(async (): Promise<void> => {
    setErr(null);
    try {
      const s = await requestStream();
      await attachStream(s);
      applyState(s, true, true);
      setCameraOn(true);
      setMicOn(true);
      void syncDeviceState(true, true);
    } catch (e) {
      setErr(mediaErr(e));
    }
  }, [requestStream, attachStream, applyState, syncDeviceState]);

  // -------------------------------------------------------------------------
  // Derived state
  // -------------------------------------------------------------------------

  const running = view === "room" && active !== null;

  const inProgressSessions = sessions.filter(
    (s) => s.interview_type === round && s.status === "in_progress"
  );
  const completedSessions: PastInterview[] = [
    ...sessions,
    ...audio.map((a) => ({
      ...a,
      audio: true,
      application_id: null,
      camera_enabled: false,
      microphone_enabled: true,
      ended_at: a.completed_at,
      created_at: a.started_at,
      updated_at: a.started_at,
    })),
  ]
    .filter((s) => s.interview_type === round && s.status === "completed")
    .sort((a, b) => b.started_at.localeCompare(a.started_at));

  const startedMs = active ? apiDate(active.started_at).getTime() : 0;
  const timerSeconds =
    active && Number.isFinite(startedMs)
      ? Math.max(0, Math.floor((now - startedMs) / 1000))
      : 0;

  const currentQuestion = active?.current_question ?? null;
  const answeredCount = active?.answered_count ?? 0;
  const maxQuestions = active?.max_questions ?? 0;
  const questionProgress =
    maxQuestions > 0 ? (answeredCount / maxQuestions) * 100 : 0;
  const lastEvaluation: EvaluationOut | null =
    evaluation !== null
      ? evaluation
      : active && active.answered.length > 0
        ? active.answered[active.answered.length - 1].evaluation
        : null;

  useEffect(() => {
    if (!running) return;
    const t = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(t);
  }, [running]);

  // -------------------------------------------------------------------------
  // Render helpers
  // -------------------------------------------------------------------------

  const ErrorBanner = ({ message }: { message: string }) => (
    <div className="p-4 rounded-lg bg-bad-tint border border-bad/25 text-bad text-sm">
      {message}
    </div>
  );

  // -------------------------------------------------------------------------
  // Home screen
  // -------------------------------------------------------------------------

  const renderHome = () => (
    <div className="min-w-0 space-y-5 [overflow-wrap:anywhere]">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl tracking-[-0.02em] font-semibold flex items-center gap-3">
            <Video size={24} className="text-brand-ink" />
            {typeLabel(round)} Interview
          </h1>
          <p className="text-soft mt-2">
            {round === "hr"
              ? "Practice the HR round on camera. Choose what it should cover."
              : "Practice technical questions on camera. Choose the skills you want to be asked about."}
          </p>
          <ol className="mt-4 flex flex-wrap gap-x-6 gap-y-2 text-sm text-ink">
            {["Answer on camera", "Your speech becomes text", "Get observations and improvements"].map((step, i) => (
              <li key={step} className="flex items-center gap-2">
                <span className="grid size-6 place-items-center rounded-full bg-brand-tint text-xs font-semibold text-brand-ink">{i + 1}</span>
                {step}
              </li>
            ))}
          </ol>
          <Link className="mt-3 inline-block text-sm text-brand-ink underline"
            to={round === "hr" ? "/dashboard/video-interview" : "/dashboard/video-interview?type=hr"}>
            Switch to {round === "hr" ? "Technical" : "HR"} Interview
          </Link>
        </div>
      </div>

      {initError && <ErrorBanner message={initError} />}
      {err && <ErrorBanner message={err} />}

      {/* ACTIVE SESSIONS */}
      {inProgressSessions.length > 0 && (
        <div className="p-6 rounded-xl bg-surface border border-line shadow-panel">
          <h2 className="text-lg font-semibold mb-4 flex items-center gap-2">
            <Clock size={18} className="text-brand-ink" /> Unfinished interview
          </h2>
          <div className="space-y-3">
            {inProgressSessions.map((s) => (
              <div
                key={s.id}
                className="p-5 rounded-xl bg-surface border border-line flex flex-wrap items-center justify-between gap-4"
              >
                <div>
                  <p className="font-semibold flex items-center gap-2">
                    {subject(s)}
                  </p>
                  <p className="text-faint text-xs mt-1">
                    started {formatDate(s.started_at)}
                  </p>
                </div>
                <div className="flex flex-wrap gap-2">
                <Button
                  variant="outline"
                  onClick={() => void discardInterview(s.id)}
                  disabled={discardingId === s.id || resumingId === s.id}
                  className="border-line-strong bg-surface text-ink hover:bg-sunken"
                >
                  Discard
                </Button>
                <Button
                  onClick={() => void resumeInterview(s.id)}
                  disabled={resumingId === s.id || discardingId === s.id}
                  className="bg-brand hover:bg-brand-hover text-on-brand"
                >
                  {resumingId === s.id ? (
                    <Loader2 size={16} className="animate-spin" />
                  ) : (
                    <Play size={16} />
                  )}
                  Continue
                </Button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      <Setup
        round={round}
        busy={starting}
        blocked={inProgressSessions.some((s) => s.application_id == null)}
        onStart={(choice) => void startInterview(choice)}
      />

      {/* PAST SESSIONS */}
      <div>
        <h2 className="text-lg font-semibold mb-4 flex items-center gap-2">
          <History size={18} className="text-faint" /> Previous sessions
        </h2>
        {completedSessions.length === 0 ? (
          <p className="text-faint">
            No completed interviews yet. Your reports will appear here.
          </p>
        ) : (
          <div className="space-y-3">
            {completedSessions.map((s) => (
              <motion.div
                key={(s.audio ? "a" : "v") + s.id}
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                className="p-5 rounded-xl bg-surface border border-line flex flex-wrap items-center justify-between gap-4"
              >
                <div>
                  <p className="font-semibold flex items-center gap-2">
                    {subject(s)}
                    {s.company_name && (
                      <span className="text-faint text-sm font-normal">{s.company_name}</span>
                    )}
                  </p>
                  <p className="text-faint text-xs mt-1">
                    ran {formatDate(s.started_at)}
                    {s.ended_at ? ` • ended ${formatDate(s.ended_at)}` : ""}{" "}
                    • {s.audio ? "audio only" : "completed"}
                  </p>
                </div>
                <div className="flex items-center gap-4">
                  {s.overall_score != null && (
                    <span
                      className={`text-2xl font-bold ${scoreColor(s.overall_score)}`}
                    >
                      {s.overall_score}
                      <span className="text-sm text-faint">/10</span>
                    </span>
                  )}
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => void viewReport(s)}
                    disabled={reportLoadingId === (s.audio ? "a" : "v") + s.id}
                    className="border border-line-strong bg-surface text-ink hover:bg-sunken border-line"
                  >
                    {reportLoadingId === (s.audio ? "a" : "v") + s.id ? (
                      <Loader2 size={14} className="animate-spin" />
                    ) : (
                      <Trophy size={14} />
                    )}
                    View Report
                  </Button>
                </div>
              </motion.div>
            ))}
          </div>
        )}
      </div>
    </div>
  );

  // -------------------------------------------------------------------------
  // Live room
  // -------------------------------------------------------------------------

  const renderRoom = () => (
    <div className="min-w-0 space-y-5 [overflow-wrap:anywhere]">
      <header className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-semibold text-ink">
            Live {active?.interview_type === "hr" ? "HR" : "Technical"} Interview
          </h1>
          <p className="text-sm text-faint">
            {active ? subject(active) : ""}
            {active?.company_name ? ` • ${active.company_name}` : ""} ·{" "}
            {elapsed(timerSeconds)}
          </p>
        </div>
        <span className="flex items-center gap-2 rounded-full bg-bad-tint px-3 py-1 text-xs font-medium text-bad">
          <span className="h-2 w-2 animate-pulse rounded-full bg-bad" />
          LIVE
        </span>
      </header>

      {err && <ErrorBanner message={err} />}

      {/* ---- Question & answer ---- */}
      {currentQuestion && (
        <div className="space-y-4 rounded-xl border border-line bg-surface p-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <Sparkles size={14} className="text-brand-ink" />
              <span className="text-xs text-faint">
                {active?.focus?.labels[currentQuestion.question_index] ?? categoryLabel(currentQuestion.category)}
              </span>
              <span className="text-xs text-faint">
                Q{answeredCount + 1} of {maxQuestions}
              </span>
            </div>
            {maxQuestions > 0 && (
              <div className="h-1.5 w-28 overflow-hidden rounded-full bg-sunken">
                <div
                  className="h-full rounded-full bg-brand transition-all"
                  style={{ width: `${questionProgress}%` }}
                />
              </div>
            )}
          </div>

          {currentQuestion.generated_by === "fallback" && currentQuestion.notice && (
            <p className="text-warn text-xs">{currentQuestion.notice}</p>
          )}

          <h2 ref={questionRef} aria-live="polite" className="text-lg font-medium leading-relaxed">
            {currentQuestion.question_text}
          </h2>
          {round === "hr" && (
            <p className="text-sm text-warn">
              {currentQuestion.category === "behavioral"
                ? "Describe the situation, your responsibility, the action you took and the result."
                : "Answer directly and give a specific example."}
            </p>
          )}
        </div>
      )}

      <div className="relative overflow-hidden rounded-xl border border-line bg-black">
        {cameraOn ? (
          <video
            ref={videoRef}
            autoPlay
            muted
            playsInline
            className="aspect-video max-h-[38vh] w-full object-contain"
          />
        ) : (
          <div className="flex aspect-video w-full flex-col items-center justify-center gap-3 bg-[#0b0d18] text-white/60">
            <CameraOff className="h-12 w-12" />
            <p className="text-sm">Camera is off</p>
          </div>
        )}

        {(!stream || (cameraLost && cameraOn)) && (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 bg-[#0b0d18]">
            <p className="text-xs text-white/60">
              {stream
                ? "Your camera disconnected. Your voice is still recorded."
                : cameraOn && micOn
                  ? "Camera feed unavailable."
                  : "Camera is off."}
            </p>
            <button
              type="button"
              onClick={() => void enableCamera()}
              disabled={recordingBusy || submitting || ending}
              className="inline-flex disabled:opacity-50 items-center gap-2 rounded-xl bg-white/10 px-4 py-2 text-xs font-medium text-white transition hover:bg-white/20"
            >
              <Camera size={14} /> {stream ? "Reconnect camera" : "Enable camera & mic"}
            </button>
          </div>
        )}
      </div>

      <div className="mt-4 flex items-center justify-center gap-3">
        <button
          type="button"
          onClick={toggleMic}
          disabled={!stream || recordingBusy || submitting || ending}
          className="inline-flex items-center gap-2 rounded-lg border border-line-strong bg-surface px-4 py-2 text-sm font-medium text-ink transition hover:bg-sunken disabled:opacity-50"
        >
          {micOn ? <Mic className="h-4 w-4" /> : <MicOff className="h-4 w-4" />}
          {micOn ? "Mute" : "Unmute"}
        </button>
        <button
          type="button"
          onClick={toggleCam}
          disabled={!stream || recordingBusy || submitting || ending}
          className="inline-flex items-center gap-2 rounded-lg border border-line-strong bg-surface px-4 py-2 text-sm font-medium text-ink transition hover:bg-sunken disabled:opacity-50"
        >
          {cameraOn ? (
            <Camera className="h-4 w-4" />
          ) : (
            <CameraOff className="h-4 w-4" />
          )}
          {cameraOn ? "Camera on" : "Camera off"}
        </button>
      </div>

      {!currentQuestion && answeredCount > 0 && (
        <div className="rounded-xl border border-line bg-surface p-5 text-center text-sm text-faint">
          All {answeredCount} questions answered — click{" "}
          <span className="font-medium text-soft">End Interview</span> to
          finish.
        </div>
      )}

      {/* ---- Answer input ---- */}
      {currentQuestion && (
        <div className="space-y-3">
          <VideoAnswerRecorder
            key={currentQuestion.id}
            stream={stream}
            enabled={micOn && !submitting && !ending}
            endpoint={"/video-interviews/" + active!.id + "/questions/" + currentQuestion.id + "/transcribe"}
            onBusy={setRecordingBusy}
            onText={setAnswer}
          />
          <div className="flex justify-end">
            <Button
              onClick={() => void submitAnswer()}
              disabled={submitting || recordingBusy || ending || !answer?.proof}
              className="bg-brand hover:bg-brand-hover text-on-brand"
            >
              {submitting ? (
                <Loader2 size={14} className="animate-spin" />
              ) : (
                <Send size={14} />
              )}
              {submitting ? "Evaluating..." : answeredCount + 1 === maxQuestions ? "Submit and see score" : "Submit Answer"}
            </Button>
          </div>
        </div>
      )}

      {/* ---- Latest evaluation ---- */}
      {lastEvaluation && (
        <div className="rounded-xl border border-line bg-surface p-5 space-y-3">
          <p className="text-xs text-faint">
            Previous answer
          </p>
          <div className="flex items-center gap-3">
            <span
              className={`text-3xl font-bold ${scoreColor(lastEvaluation.score)}`}
            >
              {lastEvaluation.score}
            </span>
            <span className="text-xs text-faint">/10</span>
            {lastEvaluation.feedback && (
              <span className="ml-4 flex-1 text-xs text-soft">
                {lastEvaluation.feedback}
              </span>
            )}
          </div>
          {!lastEvaluation.expected_answer && <p className="text-sm">{lastEvaluation.correctness} {note(lastEvaluation.notice)}</p>}
          {lastEvaluation.expected_answer && (
            <details className="rounded-lg bg-brand-tint p-4 text-sm">
              <summary className="cursor-pointer">Expected answer</summary>
              <p className="mt-2">{lastEvaluation.expected_answer}</p>
              <p className="mt-2 text-soft">{lastEvaluation.correctness} {note(lastEvaluation.notice)}</p>
            </details>
          )}
          {lastEvaluation.strengths.length > 0 && (
            <div>
              <p className="text-xs text-good mb-1">
                Observations
              </p>
              <ul className="flex flex-wrap gap-1.5">
                {lastEvaluation.strengths.map((s, i) => (
                  <li
                    key={i}
                    className="rounded-full bg-good-tint border border-good/25 px-2 py-0.5 text-xs text-good"
                  >
                    {s}
                  </li>
                ))}
              </ul>
            </div>
          )}
          {lastEvaluation.weaknesses.length > 0 && (
            <div>
              <p className="text-xs text-bad mb-1">
                Improvements
              </p>
              <ul className="flex flex-wrap gap-1.5">
                {lastEvaluation.weaknesses.map((w, i) => (
                  <li
                    key={i}
                    className="rounded-full bg-bad-tint border border-bad/25 px-2 py-0.5 text-xs text-bad"
                  >
                    {w}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      <div className="mt-2 flex items-center justify-center">
        <button
          type="button"
          onClick={() => void endInterview()}
          disabled={ending || recordingBusy || submitting}
          className="inline-flex items-center gap-2 rounded-lg bg-red-600 px-6 py-2.5 text-sm font-semibold text-white transition hover:bg-red-700 disabled:opacity-60"
        >
          {ending && <Loader2 className="h-4 w-4 animate-spin" />}
          End Interview
        </button>
      </div>
    </div>
  );

  // -------------------------------------------------------------------------
  // Report screen
  // -------------------------------------------------------------------------

  const renderReport = () => {
    const detail = reportDetail;
    const isHr = detail?.interview_type === "hr";
    // Improvements are listed once. What remains here is new, such as skills the job asks for.
    const said = new Set([...(detail?.weaknesses ?? []), ...(detail?.answered ?? []).flatMap((a) => a.evaluation.weaknesses)]);
    const topics = (detail?.recommended_topics ?? []).filter((t) => !said.has(t));

    return (
      <div className="min-w-0 space-y-5 [overflow-wrap:anywhere]">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <button
            type="button"
            onClick={backToHome}
            className="inline-flex items-center gap-2 rounded-lg border border-line-strong bg-surface px-4 py-2 text-sm font-medium text-ink transition hover:bg-sunken"
          >
            <ArrowLeft size={16} /> Back
          </button>
          <Button
            onClick={backToHome}
            className="bg-brand hover:bg-brand-hover text-on-brand"
          >
            <RotateCcw size={16} /> Start New Interview
          </Button>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl tracking-[-0.02em] font-semibold flex items-center gap-3">
              <Trophy size={24} className="text-warn" />
              {isHr ? "HR Interview Report" : "Technical Interview Report"}
            </h1>
            <p className="text-faint mt-2">
              {detail ? subject(detail) : ""}
              {detail?.focus?.level ? ` · ${detail.focus.level} level` : ""}
              {detail?.company_name ? ` · ${detail.company_name}` : ""}
            </p>
          </div>
          {detail && detail.overall_score != null && (
            <div className="text-right">
              <span className="text-faint text-sm block">Overall score</span>
              <span
                className={`text-4xl font-bold ${scoreColor(detail.overall_score)}`}
              >
                {detail.overall_score}
                <span className="text-xl text-faint">/10</span>
              </span>
            </div>
          )}
        </div>

        {!detail || detail.overall_score == null ? (
          <ErrorBanner message="The report is not available yet." />
        ) : (
          <motion.div
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            className="space-y-6"
          >
            {detail.summary && (
              <div className="p-6 rounded-xl bg-surface border border-line">
                <h2 className="text-lg font-semibold mb-2">Summary</h2>
                <p className="text-soft leading-relaxed">{detail.summary}</p>
              </div>
            )}

            <div className="grid md:grid-cols-2 gap-6">
              {detail.strengths.length > 0 && (
                <div className="p-6 rounded-xl bg-good-tint border border-good/25">
                  <h2 className="text-lg font-semibold mb-3 text-good flex items-center gap-2">
                    <CheckCircle2 size={18} /> What you did well
                  </h2>
                  <ul className="space-y-2">
                    {detail.strengths.map((s, i) => (
                      <li key={i} className="text-sm text-ink flex gap-2">
                        <span className="text-good">•</span>
                        <span>{s}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {detail.weaknesses.length > 0 && (
                <div className="p-6 rounded-xl bg-bad-tint border border-bad/25">
                  <h2 className="text-lg font-semibold mb-3 text-bad flex items-center gap-2">
                    <ChevronDown size={18} /> What to improve
                  </h2>
                  <ul className="space-y-2">
                    {detail.weaknesses.map((w, i) => (
                      <li key={i} className="text-sm text-ink flex gap-2">
                        <span className="text-bad">•</span>
                        <span>{w}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>

            {detail.answered.length > 0 && (
              <section className="space-y-4">
                <h2 className="text-lg font-semibold">Answer by answer</h2>
                {detail.answered.map(({ question, answer, evaluation }) => (
                  <article key={question.id} className="space-y-4 rounded-xl border border-line bg-surface p-5">
                    <div className="flex items-start justify-between gap-4">
                      <h3 className="font-medium">
                        {question.question_index + 1}. {question.question_text}
                      </h3>
                      <span className={`shrink-0 text-lg font-bold ${scoreColor(evaluation.score)}`}>
                        {evaluation.score}
                        <span className="text-xs text-faint">/10</span>
                      </span>
                    </div>
                    <div>
                      <p className="text-xs text-faint">What you said</p>
                      <p className="mt-1 whitespace-pre-wrap text-sm text-soft">{answer}</p>
                    </div>
                    <div className="grid gap-4 md:grid-cols-2">
                      <div>
                        <p className="text-sm font-medium text-good">Observations</p>
                        <ul className="mt-1 list-disc space-y-1 pl-5 text-sm">
                          {evaluation.strengths.length > 0
                            ? evaluation.strengths.map((s, i) => <li key={i}>{s}</li>)
                            : <li>No clear strength in this answer yet.</li>}
                        </ul>
                      </div>
                      <div>
                        <p className="text-sm font-medium text-bad">Improvements</p>
                        <ul className="mt-1 list-disc space-y-1 pl-5 text-sm">
                          {(evaluation.weaknesses.length > 0 ? evaluation.weaknesses : [evaluation.feedback]).map((w, i) => (
                            <li key={i}>{w}</li>
                          ))}
                        </ul>
                      </div>
                    </div>
                    <details className="text-sm text-soft">
                      <summary className="cursor-pointer text-brand-ink">
                        {evaluation.expected_answer ? "Expected answer and scoring" : "How this was scored"}
                      </summary>
                      {evaluation.expected_answer && <p className="mt-2 text-ink">{evaluation.expected_answer}</p>}
                      <p className="mt-2">{evaluation.correctness} {note(evaluation.notice)}</p>
                    </details>
                  </article>
                ))}
              </section>
            )}
            {detail.category_scores.length > 0 ? (
              <div className="p-6 rounded-xl bg-surface border border-line">
                <h2 className="text-lg font-semibold mb-4">
                  {detail.focus?.skills ? "Scores by skill" : detail.focus ? "Scores by section" : "Scores by category"}
                </h2>
                <ul className="space-y-4">
                  {detail.category_scores.map((c) => (
                    <li key={c.category}>
                      <div className="flex items-baseline justify-between gap-3 text-sm">
                        <span className="text-ink">{categoryLabel(c.category)}</span>
                        <span className={`font-semibold ${scoreColor(c.score)}`}>{c.score}/10</span>
                      </div>
                      <div aria-hidden className="mt-1.5 h-2 overflow-hidden rounded-full bg-sunken">
                        <div className="h-full rounded-full" style={{ width: `${c.score * 10}%`, background: scoreFill(c.score) }} />
                      </div>
                    </li>
                  ))}
                </ul>
              </div>
            ) : (
              <p className="text-faint">
                No questions were answered, so no category breakdown is
                available.
              </p>
            )}

            {note(detail.report_notice) && (
              <div className="p-4 rounded-lg bg-sunken border border-line text-soft text-sm">
                {note(detail.report_notice)}
              </div>
            )}

            {topics.length > 0 && (
              <div className="p-6 rounded-xl bg-info-tint border border-info/25">
                <h2 className="text-lg font-semibold mb-3 text-info flex items-center gap-2">
                  <BookOpen size={18} /> Recommended preparation topics
                </h2>
                <div className="flex flex-wrap gap-2">
                  {topics.map((t, i) => (
                    <span
                      key={i}
                      className="px-3 py-1.5 text-xs rounded-full bg-info-tint text-info border border-info/25"
                    >
                      {t}
                    </span>
                  ))}
                </div>
              </div>
            )}

            <div className="flex flex-wrap justify-end">
              <Button
                onClick={backToHome}
                className="bg-brand hover:bg-brand-hover text-on-brand"
              >
                <RotateCcw size={16} /> Start New Interview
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
        Loading your interviews...
      </div>
    );
  }

  switch (view) {
    case "room":
      return renderRoom();
    case "report":
      return renderReport();
    case "home":
    default:
      return renderHome();
  }
}