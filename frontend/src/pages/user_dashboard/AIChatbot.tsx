import { useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { Check, ChevronDown, Copy, History, Plus, RotateCw, SendHorizonal, Trash2 } from "lucide-react";
import { Notice, Placeholder } from "../../components/system";
import { ConfirmDelete, Modal } from "../../components/system/Modal";
import { button, control } from "../../components/system/styles";
import { api } from "../../lib/api";
import { apiDate } from "../../lib/datetime";
import { cn } from "@/lib/utils";
import ChatText from "./chat/ChatText";
import { plain } from "./chat/plain";

interface Source { chunk_id: number; chunk_index: number; section: string | null; score: number | null; content: string }
interface Application { id: number; job_title: string | null; company_name: string | null }
interface Session { id: number; application_id: number | null; title: string | null; created_at: string; updated_at: string }
interface StoredMessage { id: number; role: string; content: string; sources: Source[] }
interface Reply { session_id: number; application_id: number | null; message: StoredMessage; sources: Source[]; notice: string | null; suggestions: string[] }
interface Message { id: number; mine: boolean; content: string; sources: Source[]; notice: string | null; failed?: string }

const STORED = "recruito-chat-session";
const GENERAL = ["What should I do today?", "How can I improve my resume?", "How do I prepare for an HR interview?", "How do I introduce myself?"];

const text = (e: unknown, other: string) => e instanceof Error && e.message ? e.message : other;
const shorten = (s: string) => s.length > 60 ? s.slice(0, 57) + "..." : s;

function ago(iso: string): string {
  const at = apiDate(iso), minutes = Math.floor(Math.max(0, Date.now() - at.getTime()) / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 1440) return `${Math.floor(minutes / 60)} h ago`;
  if (minutes < 10080) return `${Math.floor(minutes / 1440)} d ago`;
  return at.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

function remembered(): number | null {
  try { return Number(localStorage.getItem(STORED)) || null; } catch { return null; }
}

function CopyButton({ content }: { content: string }) {
  const [state, setState] = useState<"" | "done" | "failed">("");
  useEffect(() => {
    if (!state) return;
    const timer = setTimeout(() => setState(""), 2000);
    return () => clearTimeout(timer);
  }, [state]);
  const copy = () => navigator.clipboard.writeText(plain(content)).then(() => setState("done"), () => setState("failed"));
  return <button type="button" onClick={copy} className="rc-focus inline-flex min-h-8 items-center gap-1.5 rounded-md px-1.5 text-xs text-faint transition-colors hover:text-ink">
    {state === "done" ? <Check size={14} aria-hidden /> : <Copy size={14} aria-hidden />}
    <span aria-live="polite">{state === "done" ? "Copied" : state === "failed" ? "Could not copy" : "Copy answer"}</span>
  </button>;
}

function Sources({ sources }: { sources: Source[] }) {
  return <details className="group text-sm">
    <summary className="rc-focus inline-flex min-h-8 cursor-pointer list-none items-center gap-1 rounded-md px-1.5 text-xs text-faint transition-colors hover:text-ink">
      Used from your resume and job: {sources.length}<ChevronDown size={14} aria-hidden className="transition-transform group-open:rotate-180 motion-reduce:transition-none" />
    </summary>
    <ol className="mt-2 space-y-3 border-l-2 border-line pl-4">{sources.map((s, i) => <li key={i}>
      <p className="text-xs font-medium">[{i + 1}] {s.section ?? "Resume"}</p>
      <p className="mt-0.5 whitespace-pre-wrap text-soft [overflow-wrap:anywhere]">{s.content}</p>
    </li>)}</ol>
  </details>;
}

function Chips({ options, label, disabled, onPick }: { options: string[]; label: string; disabled: boolean; onPick: (question: string) => void }) {
  return <ul aria-label={label} className="flex flex-wrap gap-2">{options.map(o => <li key={o} className="max-w-full">
    <button type="button" disabled={disabled} onClick={() => onPick(o)} className="rc-focus min-h-10 rounded-lg border border-line-strong bg-surface px-3.5 py-2 text-left text-sm text-ink transition-colors hover:bg-sunken disabled:opacity-50 sm:min-h-9 sm:py-1.5">{o}</button>
  </li>)}</ul>;
}

export default function AIChatbot() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [slow, setSlow] = useState(false);
  const [starting, setStarting] = useState(true);
  const [opening, setOpening] = useState(false);
  const [error, setError] = useState("");
  const [applications, setApplications] = useState<Application[]>([]);
  const [about, setAbout] = useState<number | null>(null);
  const [sessions, setSessions] = useState<Session[]>([]);
  const [current, setCurrent] = useState<number | null>(null);
  const [starters, setStarters] = useState<string[]>([]);
  const [next, setNext] = useState<string[]>([]);
  const [listOpen, setListOpen] = useState(false);
  const [removing, setRemoving] = useState<Session | null>(null);
  const [deleting, setDeleting] = useState(false);

  const scroller = useRef<HTMLDivElement>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const newest = useRef<HTMLLIElement>(null);
  const localId = useRef(0);
  const busy = sending || starting || opening;
  const lastQuestion = messages.map(m => m.mine).lastIndexOf(true);

  const open = useCallback(async (session: Session) => {
    setOpening(true);
    setError("");
    setNext([]);
    setCurrent(session.id);
    setAbout(session.application_id);
    setMessages([]);
    try {
      const list = await api.get<StoredMessage[]>(`/chat/sessions/${session.id}/messages`);
      setMessages(list.map(m => ({ id: m.id, mine: m.role === "user", content: m.content, sources: m.sources ?? [], notice: null })));
    } catch (e) {
      setCurrent(null);
      setError(`This conversation could not be opened. ${text(e, "")}`);
    } finally {
      setOpening(false);
    }
  }, []);

  const load = useCallback(async () => {
    setStarting(true);
    setError("");
    try {
      const [sent, past] = await Promise.all([api.get<Application[]>("/applications"), api.get<Session[]>("/chat/sessions")]);
      setApplications(sent);
      setSessions(past);
      const last = past.find(s => s.id === remembered());
      if (last) await open(last);
    } catch (e) {
      setError(`Your conversations could not be loaded. ${text(e, "")}`);
    } finally {
      setStarting(false);
    }
  }, [open]);
  useEffect(() => { void load(); }, [load]);

  useEffect(() => {
    let left = false;
    api.get<string[]>("/chat/suggestions" + (about === null ? "" : `?application_id=${about}`))
      .then(list => { if (!left) setStarters(list); }, () => { if (!left) setStarters(GENERAL); });
    return () => { left = true; };
  }, [about]);

  useEffect(() => {
    if (starting) return;
    try {
      if (current === null) localStorage.removeItem(STORED); else localStorage.setItem(STORED, String(current));
    } catch { /* Without storage the last conversation is just not opened again. */ }
  }, [current, starting]);

  // The newest question stays at the top, so a long answer is read from its beginning.
  useEffect(() => {
    const box = scroller.current, item = newest.current;
    if (!box || !item) return;
    const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    box.scrollTo({ top: box.scrollTop + item.getBoundingClientRect().top - box.getBoundingClientRect().top - 16, behavior: calm ? "auto" : "smooth" });
  }, [messages, sending]);

  useEffect(() => {
    if (!sending) return;
    const timer = setTimeout(() => setSlow(true), 6000);
    return () => { clearTimeout(timer); setSlow(false); };
  }, [sending]);

  useEffect(() => {
    const el = field.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  }, [input]);

  const ask = async (question: string) => {
    const content = question.trim();
    if (!content || busy) return;
    const id = --localId.current;
    setMessages(prev => [...prev.filter(m => !m.failed), { id, mine: true, content, sources: [], notice: null }]);
    setNext([]);
    setSending(true);
    try {
      const reply = await api.post<Reply>("/chat", { message: content, application_id: about, session_id: current });
      setCurrent(reply.session_id);
      setAbout(reply.application_id);
      setMessages(prev => [...prev, { id: reply.message.id, mine: false, content: reply.message.content, sources: reply.sources ?? [], notice: reply.notice }]);
      setNext(reply.suggestions ?? []);
      setSessions(prev => {
        const now = new Date().toISOString(), known = prev.find(s => s.id === reply.session_id);
        return [{ id: reply.session_id, application_id: reply.application_id, title: known?.title ?? shorten(content), created_at: known?.created_at ?? now, updated_at: now }, ...prev.filter(s => s !== known)];
      });
    } catch (e) {
      setMessages(prev => prev.map(m => m.id === id ? { ...m, failed: text(e, "Please try again.") } : m));
    } finally {
      setSending(false);
    }
  };

  const send = (e?: FormEvent) => {
    e?.preventDefault();
    if (busy || !input.trim()) return;
    void ask(input);
    setInput("");
    field.current?.focus();
  };
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(); }
  };
  const pick = (question: string) => { void ask(question); field.current?.focus({ preventScroll: true }); };

  const fresh = (application: number | null = null) => {
    setCurrent(null);
    setAbout(application);
    setMessages([]);
    setNext([]);
    setError("");
    setListOpen(false);
  };

  const remove = async () => {
    if (!removing) return;
    setDeleting(true);
    try {
      await api.del<void>(`/chat/sessions/${removing.id}`);
      setSessions(prev => prev.filter(s => s.id !== removing.id));
      if (current === removing.id) fresh();
    } catch (e) {
      setError(`The conversation could not be deleted. ${text(e, "")}`);
    } finally {
      setDeleting(false);
      setRemoving(null);
    }
  };

  const past = sessions.length ? <ul className="space-y-1">{sessions.map(s => {
    const job = applications.find(a => a.id === s.application_id)?.job_title, title = s.title ?? "Conversation";
    return <li key={s.id} className={cn("flex items-center rounded-lg transition-colors", s.id === current ? "bg-brand-tint" : "hover:bg-sunken")}>
      <button type="button" disabled={busy} aria-current={s.id === current ? "true" : undefined} onClick={() => { setListOpen(false); if (s.id !== current) void open(s); }} className="rc-focus min-w-0 flex-1 rounded-lg px-3 py-2 text-left">
        <span className="line-clamp-2 text-sm text-ink [overflow-wrap:anywhere]">{title}</span>
        <span className="mt-0.5 block truncate text-xs text-faint">{ago(s.updated_at)}{job && ` · ${job}`}</span>
      </button>
      <button type="button" disabled={busy} aria-label={`Delete conversation: ${title}`} onClick={() => { setListOpen(false); setRemoving(s); }} className={cn(button.icon, "mr-1 hover:text-bad")}><Trash2 size={15} aria-hidden /></button>
    </li>;
  })}</ul> : <p className="px-3 text-sm text-faint">{starting ? "Loading…" : "No conversations yet."}</p>;

  return <div className="flex h-[calc(100dvh-5.5rem)] min-h-[30rem] w-full overflow-hidden rounded-xl border border-line bg-surface text-ink shadow-panel sm:h-[calc(100dvh-6.5rem)] lg:h-[calc(100dvh-8.5rem)]">
    <aside aria-label="Past conversations" className="hidden w-64 shrink-0 flex-col border-r border-line xl:flex">
      <h2 className="px-5 pb-2 pt-5 text-[15px] font-semibold tracking-normal">Conversations</h2>
      <div className="min-h-0 flex-1 overflow-y-auto px-2 pb-3">{past}</div>
    </aside>

    <div className="flex min-w-0 flex-1 flex-col">
      <header className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-line px-4 py-3 sm:px-6">
        <h1 className="mr-auto text-lg font-semibold tracking-[-0.01em]">AI Assistant</h1>
        <button type="button" onClick={() => setListOpen(true)} aria-label="History" className={cn(button.secondary, "xl:hidden")}><History size={16} aria-hidden /><span className="max-sm:hidden">History</span></button>
        <button type="button" disabled={sending || opening || (!messages.length && current === null)} onClick={() => { fresh(); field.current?.focus(); }} aria-label="New chat" className={button.secondary}><Plus size={16} aria-hidden /><span className="max-sm:hidden">New chat</span></button>
        {applications.length > 0 && <div className="flex w-full items-center gap-2 sm:w-auto">
          <label htmlFor="chat-application" className="shrink-0 text-sm text-soft">About</label>
          <select id="chat-application" value={about ?? ""} disabled={busy} onChange={e => fresh(e.target.value ? Number(e.target.value) : null)} className={cn(control, "w-full truncate sm:w-64")}>
            <option value="">Everything</option>
            {applications.map(a => <option key={a.id} value={a.id}>{a.job_title ?? `Application ${a.id}`}{a.company_name && `, ${a.company_name}`}</option>)}
          </select>
        </div>}
      </header>

      <div ref={scroller} className="min-h-0 flex-1 overflow-y-auto px-4 py-5 sm:px-6">
        <div className="mx-auto max-w-3xl space-y-6">
          {error && <Notice tone="bad" onDismiss={() => setError("")}>{error} <button type="button" onClick={() => void load()} className="rc-focus rounded font-medium underline underline-offset-4">Try again</button></Notice>}

          {starting || opening ? <div role="status"><span className="sr-only">Loading conversation</span><div className="space-y-4"><Placeholder className="ml-auto h-10 w-1/2" /><Placeholder className="h-28 w-5/6" /></div></div>
            : !messages.length && <div className="space-y-5 pt-2 sm:pt-8">
              <div>
                <h2 className="font-display text-[26px] font-semibold leading-tight tracking-[-0.02em]">What do you want to know?</h2>
                <p className="mt-2 max-w-[58ch] text-[15px] text-soft">Ask about your interviews, offers, applications and resume, or get ready for an interview. You can also write in Hinglish.</p>
              </div>
              <Chips options={starters} label="Suggested questions" disabled={busy} onPick={pick} />
            </div>}

          <ol role="log" aria-live="polite" aria-label="Conversation" className="space-y-6">{messages.map((m, i) => m.mine
            ? <li key={m.id} ref={i === lastQuestion ? newest : undefined} className="flex flex-col items-end gap-1.5">
                <p className="max-w-[85%] whitespace-pre-wrap rounded-xl rounded-br-md bg-brand px-4 py-2.5 text-[15px] leading-relaxed text-on-brand [overflow-wrap:anywhere]"><span className="sr-only">You: </span>{m.content}</p>
                {m.failed && <div role="alert" className="flex flex-wrap items-center justify-end gap-x-3 gap-y-1 text-sm text-bad">
                  <span>Not answered. {m.failed}</span>
                  <button type="button" disabled={busy} onClick={() => void ask(m.content)} className={button.small}><RotateCw size={14} aria-hidden />Try again</button>
                </div>}
              </li>
            : <li key={m.id} className="space-y-2">
                <span className="sr-only">Assistant: </span>
                <ChatText content={m.content} />
                {m.notice && <p className="text-sm text-warn">{m.notice}</p>}
                <div className="-ml-1.5 flex flex-wrap items-start gap-x-3">
                  <CopyButton content={m.content} />
                  {m.sources.length > 0 && <Sources sources={m.sources} />}
                </div>
              </li>)}</ol>

          {sending && <p role="status" className="flex items-center gap-2.5 text-sm text-soft">
            <span aria-hidden className="flex gap-1">{[0, 150, 300].map(d => <span key={d} className="size-1.5 rounded-full bg-brand motion-safe:animate-pulse" style={{ animationDelay: `${d}ms` }} />)}</span>
            {slow ? "Still working on it. This can take a few more seconds." : "Writing an answer…"}
          </p>}
          {!busy && next.length > 0 && <Chips options={next} label="Questions you can ask next" disabled={busy} onPick={pick} />}
        </div>
      </div>

      <form onSubmit={send} className="border-t border-line px-4 py-3 sm:px-6">
        <div className="mx-auto max-w-3xl">
          <label htmlFor="chat-question" className="sr-only">Your question</label>
          <div className="flex items-end gap-2">
            <textarea id="chat-question" ref={field} value={input} rows={1} maxLength={4000} placeholder="Ask a question" onChange={e => setInput(e.target.value)} onKeyDown={onKey} aria-describedby="chat-hint"
              className={cn(control, "min-h-11 flex-1 resize-none py-2.5 text-base leading-normal sm:text-[15px]")} />
            <button type="submit" disabled={busy || !input.trim()} aria-label="Send question" className={cn(button.primary, "size-11 shrink-0 px-0 sm:min-h-11 sm:px-0")}><SendHorizonal size={18} aria-hidden /></button>
          </div>
          <p id="chat-hint" className="mt-1.5 text-xs text-faint">Your account details and messages stay in RecruitO. Check important advice yourself.</p>
        </div>
      </form>
    </div>

    {listOpen && <Modal title="Conversations" size="sm" onClose={() => setListOpen(false)}><div className="-mx-2">{past}</div></Modal>}
    {removing && <ConfirmDelete title="Delete this conversation?" confirm="Delete" working="Deleting…" busy={deleting} onClose={() => setRemoving(null)} onConfirm={() => void remove()}>
      <p>“{removing.title ?? "Conversation"}” and all its messages will be deleted. This cannot be undone.</p>
    </ConfirmDelete>}
  </div>;
}
