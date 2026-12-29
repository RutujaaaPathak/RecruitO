import { useAuthStore } from "../store/AuthStore";
import { api, BASE_URL, NetworkError } from "./api";

/** One piece of background work of the signed-in candidate. The server never sends hidden data here. */
export interface Job {
  id: string;
  kind: "assessment_answer" | "assessment_sample" | "practice_submit" | "practice_run";
  status: "created" | "queued" | "running" | "retry_pending" | "succeeded" | "failed" | "timed_out" | "cancelled" | "dead_lettered";
  stage: string | null;
  message: string;
  delayed: boolean;
  finished: boolean;
  done: number | null;
  total: number | null;
  attempt: number;
  question: number | null;
  current: boolean;
  accepted_at: string;
  result: unknown;
}

const isJob = (value: unknown): value is Job =>
  !!value && typeof value === "object" && "accepted_at" in value && "finished" in value;

/**
 * Send code. A server with an execution engine answers with a job, an older one with the result itself.
 * With `repeat`, a request whose answer was lost is sent again under the same key, so it is stored only once.
 */
export async function sendCode<T>(path: string, body: unknown, repeat = false): Promise<{ job?: Job & { answer?: unknown }; result?: T }> {
  const headers = { Prefer: "respond-async", "Idempotency-Key": crypto.randomUUID() };
  for (let tries = 0; ; tries++) {
    try {
      const data = await api.post<unknown>(path, body, headers);
      return isJob(data) ? { job: data } : { result: data as T };
    } catch (error) {
      if (!repeat || tries === 3 || !(error instanceof NetworkError)) throw error;
      await new Promise(done => setTimeout(done, 700 * 2 ** tries));
    }
  }
}

// --- following jobs ---------------------------------------------------------------------------------------
// One stream serves the whole page. It is open only while something is running. Polling covers every gap.
type Listener = (job: Job) => void;
const followed = new Map<string, { listener: Listener; since: number }>();
let stream: AbortController | null = null;
let live = false;
let timer: number | undefined;

function deliver(job: Job) {
  const entry = followed.get(job.id);
  if (!entry) return;
  if (job.finished) followed.delete(job.id);
  entry.listener(job);
  if (!followed.size) halt();
}

function halt() {
  stream?.abort();
  stream = null;
  live = false;
  window.clearTimeout(timer);
  timer = undefined;
}

async function poll() {
  timer = undefined;
  await Promise.all([...followed.keys()].map(async id => {
    try {
      deliver(await api.get<Job>("/executions/" + id));
    } catch (error) {
      if ((error as { status?: number }).status === 404) followed.delete(id);
    }
  }));
  schedule();
}

function schedule() {
  if (!followed.size || timer !== undefined) return;
  const oldest = Math.min(...[...followed.values()].map(entry => entry.since));
  timer = window.setTimeout(() => void poll(), live ? 10_000 : Date.now() - oldest < 30_000 ? 1_200 : 3_000);
}

async function listen() {
  if (stream) return;
  const mine = stream = new AbortController();
  let wait = 1_000;
  while (stream === mine && followed.size) {
    try {
      const token = useAuthStore.getState().token;
      if (!token) return halt();
      // fetch instead of EventSource, because the token belongs in a header and not in an address.
      const response = await fetch(BASE_URL + "/executions/stream", { headers: { Authorization: "Bearer " + token }, signal: mine.signal });
      if (!response.ok || !response.body) throw new Error("No stream");
      const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
      live = true;
      wait = 1_000;
      let text = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        text += value;
        const parts = text.split("\n\n");
        text = parts.pop() ?? "";
        for (const part of parts) {
          const data = part.split("\n").find(line => line.startsWith("data: "));
          if (part.includes("event: busy")) wait = 30_000;          // Too many tabs. This one polls.
          else if (data) deliver(JSON.parse(data.slice(6)) as Job);
        }
      }
    } catch { /* Polling goes on while the stream is away. */ }
    if (stream !== mine) return;
    if (live) {
      live = false;
      window.clearTimeout(timer);
      timer = undefined;
      schedule();
    }
    await new Promise(done => setTimeout(done, wait));
    wait = Math.min(30_000, wait * 2);
  }
  if (stream === mine) stream = null;
}

/** Report every change of a job until it ends. Returns a function that stops reporting, not the job. */
export function follow(id: string, listener: Listener): () => void {
  followed.set(id, { listener, since: Date.now() });
  schedule();
  void listen();
  return () => {
    if (followed.get(id)?.listener === listener) followed.delete(id);
    if (!followed.size) halt();
  };
}

export const cancelJob = (id: string) => api.post<Job>("/executions/" + id + "/cancel");
