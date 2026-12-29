import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";

export interface Transcript { text: string; preview: string; proof: string }
interface Props {
  stream: MediaStream | null;
  localOnly?: boolean;
  enabled: boolean;
  endpoint: string;
  onBusy: (busy: boolean) => void;
  onText: (result: Transcript | null) => void;
}

function stop(stream: MediaStream | null) {
  stream?.getTracks().forEach(t => t.stop());
}

// Keep the preview alive when the recorder remounts for the next question.
export function InterviewCamera({ onStream }: { onStream: (s: MediaStream | null) => void }) {
  const video = useRef<HTMLVideoElement>(null);
  const [message, setMessage] = useState("");
  const [waiting, setWaiting] = useState(false);
  const current = useRef<MediaStream | null>(null);
  const generation = useRef(0);
  const connect = useCallback(async () => {
    const id = ++generation.current;
    setWaiting(true);
    setMessage("");
    stop(current.current);
    onStream(null);
    try {
      if (!navigator.mediaDevices?.getUserMedia) throw new Error("Use HTTPS or localhost to access your microphone.");
      let media: MediaStream;
      try {
        media = await navigator.mediaDevices.getUserMedia({audio:true, video:{facingMode:"user",width:{ideal:640},height:{ideal:480}}});
      } catch {
        if (generation.current !== id) return;
        media = await navigator.mediaDevices.getUserMedia({audio:true});
        if (generation.current === id) setMessage("Camera unavailable. You can still record audio or retry camera access.");
      }
      if (generation.current !== id) { stop(media); return; }
      current.current = media;
      onStream(media);
      if (video.current) video.current.srcObject = media;
      media.getTracks().forEach(track => {
        track.onended = () => {
          if (generation.current !== id) return;
          setMessage("Device disconnected. Reconnect and retry.");
          if (track.kind === "audio") onStream(null);
        };
      });
    } catch (error) {
      if (generation.current === id) setMessage(error instanceof DOMException ?
        "Microphone unavailable. Allow access in site settings, close other camera apps and retry." :
        "Open this interview over HTTPS or localhost and allow microphone access.");
    } finally {
      if (generation.current === id) setWaiting(false);
    }
  }, [onStream]);
  useEffect(() => {
    void connect();
    const counter = generation;
    const device = current;
    return () => { counter.current++; stop(device.current); };
  }, [connect]);
  return <div className="space-y-2">
    <video ref={video} muted autoPlay playsInline aria-label="Camera preview"
      className="w-full max-h-52 rounded-xl bg-black object-contain" />
    {waiting && <p role="status">Allow camera and microphone access to begin.</p>}
    {message && <p role="alert" className="text-warn">{message} <button type="button" className="underline" onClick={() => void connect()}>Retry access</button></p>}
  </div>;
}

function pcm(blocks: Float32Array[], rate: number) {
  const length = blocks.reduce((sum, b) => sum + b.length, 0);
  const source = new Float32Array(length);
  let offset = 0;
  for (const block of blocks) { source.set(block, offset); offset += block.length; }
  const ratio = rate / 16000;
  const output = new Float32Array(Math.floor(length / ratio));
  let cursor = 0;
  for (let i = 0; i < output.length; i++) {
    const end = Math.floor((i + 1) * ratio);
    const start = cursor;
    let sum = 0;
    while (cursor < end) sum += source[cursor++];
    output[i] = Math.max(-1, Math.min(1, sum / Math.max(1, cursor - start)));
  }
  return new Blob([output.buffer], { type: "application/octet-stream" });
}

export default function VideoAnswerRecorder({ stream, enabled, endpoint, onBusy, onText, localOnly }: Props) {
  const [phase, setPhase] = useState<"ready"|"starting"|"recording"|"processing"|"review">("ready");
  const [live, setLive] = useState("");
  const [result, setResult] = useState<Transcript | null>(null);
  const [error, setError] = useState("");
  const [seconds, setSeconds] = useState(0);
  const [url, setUrl] = useState("");
  const generation = useRef(0);
  const release = useRef<() => void>(() => {});
  const finish = useRef<() => void>(() => {});
  const lastAudio = useRef<Blob | null>(null);
  const videoMode = endpoint.startsWith("/video-interviews");
  const dispose = useCallback(() => { generation.current++; release.current(); }, []);
  useEffect(() => dispose, [dispose]);
  useEffect(() => () => { if (url) URL.revokeObjectURL(url); }, [url]);

  async function recognize(data: Blob, preview: boolean) {
    const body = new FormData();
    body.append("audio", data, "voice.pcm");
    return api.upload<Transcript>(endpoint + (preview ? "?preview=true" : ""), body);
  }

  async function finalize(data: Blob, id: number) {
    lastAudio.current = data;
    onBusy(true);
    setPhase("processing");
    setError("");
    try {
      const response = await recognize(data, false);
      if (id !== generation.current) return;
      setLive(response.text);
      setResult(response);
      onText(response);
    } catch (e) {
      if (id === generation.current) {
        setLive("");
        setError(e instanceof Error ? e.message : "Transcription failed. Retry or retake.");
      }
    } finally {
      if (id === generation.current) { onBusy(false); setPhase("review"); }
    }
  }

  async function start() {
    if (!stream || !enabled) return;
    const mic = stream.getAudioTracks()[0];
    if (!mic || !mic.enabled || mic.readyState !== "live") {
      setError("Enable your microphone and retry."); return;
    }
    const id = ++generation.current;
    release.current();
    lastAudio.current = null;
    setUrl(""); setLive(""); setError(""); setSeconds(0); setResult(null);
    onBusy(true); onText(null); setPhase("starting");
    let timer = 0;
    let context: AudioContext | undefined;
    let media: MediaRecorder | undefined;
    let node: AudioWorkletNode | undefined;
    let done = false;
    const failed = () => {
      if (generation.current !== id || done) return;
      done = true;
      release.current();
      setPhase("ready"); onBusy(false);
      setError("Recording interrupted. Check the microphone and browser permissions, then try again.");
    };
    release.current = () => {
      window.clearInterval(timer);
      mic.removeEventListener("ended", failed);
      node?.disconnect();
      if (context && context.state !== "closed") void context.close();
      if (media?.state === "recording") media.stop();
    };
    try {
      const audio = new AudioContext();
      context = audio;
      await audio.resume();
      await audio.audioWorklet.addModule("/interview-audio.js");
      if (generation.current !== id) return;
      const source = audio.createMediaStreamSource(stream);
      const tap = new AudioWorkletNode(audio, "interview-audio");
      node = tap;
      const blocks: Float32Array[] = [];
      const chunks: Blob[] = [];
      const rate = audio.sampleRate;
      let pending = false;
      let stopped = false;
      let nextPreview = 3;
      let stable = "";
      let offset = 0;
      const begin = Date.now();
      mic.addEventListener("ended", failed);
      tap.onprocessorerror = failed;
      tap.port.onmessage = ({ data }: MessageEvent<Float32Array | null>) => {
        if (done || id !== generation.current) return;
        if (data !== null) { blocks.push(data); return; }
        done = true;
        release.current();
        void finalize(pcm(blocks, rate), id);
      };
      if (videoMode && window.MediaRecorder) {
        const recorder = new MediaRecorder(stream, {videoBitsPerSecond: 800000});
        media = recorder;
        recorder.ondataavailable = e => { if (e.data.size) chunks.push(e.data); };
        recorder.onerror = failed;
        recorder.onstop = () => {
          if (id === generation.current && chunks.length)
            setUrl(URL.createObjectURL(new Blob(chunks, {type: recorder.mimeType})));
        };
        recorder.start();
      }
      source.connect(tap);
      tap.connect(audio.destination);
      finish.current = () => {
        if (stopped || done) return;
        stopped = true;
        window.clearInterval(timer);
        setPhase("processing");
        tap.port.postMessage("flush");
        timer = window.setTimeout(failed, 3000);
      };
      setPhase("recording");
      timer = window.setInterval(() => {
        const elapsed = Math.floor((Date.now() - begin) / 1000);
        setSeconds(elapsed);
        if (elapsed >= 180) { finish.current(); return; }
        if (elapsed < nextPreview || pending) return;
        nextPreview = elapsed + 3;
        pending = true;
        const end = blocks.length;
        const part = pcm(blocks.slice(offset, end), rate);
        void recognize(part, true).then(response => {
          if (done || stopped || generation.current !== id) return;
          const draft = (stable + " " + response.text).trim();
          setError("");
          setLive(draft);
          if (part.size >= 15 * 64000) { stable = draft; offset = end; }
        }).catch(() => {
          if (done || stopped || generation.current !== id) return;
          setError("Live text unavailable. Check your microphone and keep speaking. We will retry automatically.");
          // Silence or a temporary interruption should not discard the recording.
          if (part.size > 20 * 64000) offset = end;
        }).finally(() => { pending = false; });
      }, 400);
    } catch { failed(); }
  }

  const idle = phase === "review" || phase === "ready";
  return <section className="space-y-3 mt-4">
    <div className="rounded-lg border border-line p-4 text-sm text-soft">
      <h3 className="font-medium text-ink">How to answer</h3>
      <ol className="mt-2 list-decimal space-y-1 pl-5">
        <li>Click <strong className="font-medium text-ink">Start Recording</strong> and answer in English. You have up to 3 minutes.</li>
        <li>Click <strong className="font-medium text-ink">Stop Recording</strong> when you finish.</li>
        <li>Read the text of your answer. If something is wrong, click <strong className="font-medium text-ink">Retake Answer</strong>.</li>
        <li>{localOnly ? "Move on to the next question or submit when you are happy with it." : <>Click <strong className="font-medium text-ink">Submit</strong> to get your score and feedback.</>}</li>
      </ol>
      <p className="mt-2">Tip: speak clearly in a quiet place, and leave out personal details such as phone numbers.</p>
    </div>
    <div className="flex flex-wrap gap-3 items-center">
      {phase === "recording" ?
        <button type="button" className="rounded-lg bg-red-600 px-4 py-3 text-white hover:bg-red-700" onClick={() => finish.current()}>Stop Recording</button> :
        <button type="button" className="rounded-lg bg-brand px-4 py-3 text-on-brand hover:bg-brand-hover disabled:opacity-50" disabled={!enabled || !stream || !idle} onClick={() => void start()}>
          {phase === "review" ? "Retake Answer" : "Start Recording"}
        </button>}
      <span role="status" className="text-sm text-ink">
        {phase === "recording" ? "Recording " + seconds + "s / 180s" :
         phase === "processing" ? "Finalizing transcript..." :
         phase === "starting" ? "Starting microphone..." : !stream ? "Waiting for microphone" :
         phase === "review" && result ? "Review your answer before submitting." : ""}
      </span>
    </div>
    <div className="rounded-lg bg-sunken p-4">
      <h3 className="font-medium text-brand-ink">{result ? "Final transcript" : "Live transcript"}</h3>
      <p aria-live="polite" className="mt-2 max-h-52 overflow-auto whitespace-pre-wrap">{live || "Your speech will appear here."}</p>
      {result && localOnly && <details className="mt-3 text-sm text-soft">
        <summary className="cursor-pointer">Redacted transcript for evaluation</summary>
        <p>{result.preview}</p>
      </details>}
    </div>
    {error && <p role="alert" className="text-warn">{error}</p>}
    {error && lastAudio.current && idle && <button type="button" className="underline" onClick={() => void finalize(lastAudio.current!, ++generation.current)}>Retry transcription</button>}
    {url && <video aria-label="Review recording" className="w-full max-w-sm rounded-lg" controls playsInline src={url} />}
  </section>;
}
