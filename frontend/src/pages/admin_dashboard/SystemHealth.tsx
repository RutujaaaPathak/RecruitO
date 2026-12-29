import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { AlertTriangle, CheckCircle2, CircleSlash, X } from "lucide-react";
import { api } from "../../lib/api";
import { button, field, message, panel, useAdmin, heading, when as time } from "./adminRequests";
import { Facts, Notice, PageHeader, Panel, PanelHeader, Placeholder, Tag } from "../../components/system";
import { button as buttons, table } from "../../components/system/styles";
import { Ask } from "./AdminData";

type Part = "official" | "practice" | "background";
type Times = { p50: number | null; p95: number | null; p99: number | null };
interface Summary { graded: number; unresolved: number; compile_errors: number; retries: number; run_ms: Times; wait_ms: Times; total_ms: Times }
interface Overview {
  checks: { database: string; migrations: string; execution: string; code_workers: number; redis: string };
  mode: string; live: boolean; pending: string | null; machine: { cpu: number; memory: number };
  queues?: Record<Part, { waiting: number; retrying: number; running: number; unresolved: number; oldest: string | null }>;
  unresolved_official?: number; hour?: Partial<Record<Part, Summary>>; day?: Partial<Record<Part, Summary>>;
  workers?: { id: string; name: string; classes: string[]; slots: number; busy: number; docker: boolean | null; alive: boolean; stopped: string | null; beat: string }[];
}
interface Row { id: string; kind: string; status: string; language: string | null; attempts: number; most: number; error: string | null; outcome: string | null; resolution: string | null;
  accepted: string; run_ms: number | null; wait_ms: number | null; correlation: string; can: ("retry" | "cancel" | "void")[] }
interface Detail extends Row { assessment: string | null;
  tries: { number: number; worker: string | null; started: string; outcome: string | null; error: string | null; run_ms: number | null }[];
  history: { before: string | null; after: string; reason: string | null; at: string }[];
  actions: { actor: string; action: string; reason: string; before: string; at: string }[] }

const KIND: Record<string, string> = { assessment_answer: "Assessment answer", assessment_sample: "Assessment examples", practice_submit: "Practice submission", practice_run: "Practice run", ai_generation: "Question generation" };
const PART: Record<Part, string> = { official: "Assessments", practice: "Practice", background: "Question generation" };
const FAULT: Record<string, string> = { sandbox: "Code runner unavailable", worker_lost: "Worker stopped", timeout: "Took too long", database: "Database interruption", missing: "Question no longer exists", internal: "Unexpected error" };
const MODE: Record<string, string> = { local: "inside the API", distributed: "in separate workers", off: "during the request" };
const ACTION = { retry: "Grade again", cancel: "Cancel", void: "Take out of the result" };
const STATE: Record<string, string> = { created: "accepted", queued: "waiting", retry_pending: "will be tried again", succeeded: "finished", dead_lettered: "stopped after repeated faults", timed_out: "stopped, took too long", failed: "stopped, cannot be repeated" };
const words = (value: string | null) => value ? value.replace(/_/g, " ") : "-";
const first = (value: string) => value.charAt(0).toUpperCase() + value.slice(1);
const span = (ms: number | null | undefined) => ms == null ? "-" : ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`;

function Check({ name, ok, children }: { name: string; ok: boolean | null; children: string }) {
  const Icon = ok === null ? CircleSlash : ok ? CheckCircle2 : AlertTriangle;
  return <div className="bg-surface p-4 sm:p-5">
    <p className="text-sm text-soft">{name}</p>
    <p className={"mt-1 flex items-center gap-2 font-medium " + (ok === null ? "text-ink" : ok ? "text-good" : "text-warn")}><Icon size={17} aria-hidden />{children}</p>
  </div>;
}

function Job({ id, close, changed }: { id: string; close: () => void; changed: () => void }) {
  const { data, error, reload } = useAdmin<Detail>("execution/jobs/" + id);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState("");
  const [asking, setAsking] = useState(false);
  const act = async (action: Row["can"][number]) => {
    setAsking(false);
    setBusy(true); setFailed("");
    try { await api.post("/admin/execution/jobs/" + id, { action, reason: reason.trim() }); setReason(""); reload(); changed(); }
    catch (e) { setFailed(message(e)); }
    finally { setBusy(false); }
  };
  // The list below can be long, so the details come to the reader.
  const top = useRef<HTMLElement>(null);
  useEffect(() => { top.current?.scrollIntoView({ block: "start" }); }, []);
  return <section ref={top} aria-label="Job details" className={panel + " space-y-4"}>
    {asking && <Ask title="Take this question out of the candidate's result?" confirm={ACTION.void} danger close={() => setAsking(false)} run={() => void act("void")}>It then counts neither for nor against them.</Ask>}
    <div className="flex items-start justify-between gap-3">
      <div className="min-w-0"><h2 className={heading}>{data ? KIND[data.kind] : "Job"}</h2><p className="break-all text-sm text-faint">{id}</p></div>
      <button type="button" aria-label="Close details" className={buttons.icon} onClick={close}><X size={16} /></button>
    </div>
    {error && <p role="alert" className="text-bad">{error}</p>}
    {!data && !error && <p className="text-soft">Loading...</p>}
    {data && <>
      <Facts className="lg:grid-cols-4" items={[["State", first(data.resolution === "void" ? "taken out of the result" : STATE[data.status] ?? words(data.status))], ["Attempts", `${data.attempts} of ${data.most}`], ["Assessment", data.assessment ?? "None"], ["Last fault", data.error ? FAULT[data.error] ?? words(data.error) : "None"],
        ["Accepted", time(data.accepted)], ["Waited", span(data.wait_ms)], ["Ran", span(data.run_ms)], ["Correlation", data.correlation]]} />
      {data.can.length > 0 && <div className="space-y-3 rounded-lg bg-sunken p-4">
        <label className="block text-sm font-medium">Reason, kept in the history
          <input className={field + " mt-1 w-full"} value={reason} maxLength={500} onChange={e => setReason(e.target.value)} placeholder="For example: runner image repaired" /></label>
        <div className="flex flex-wrap gap-2">{data.can.map(action => <button key={action} className={button} disabled={busy || reason.trim().length < 5} onClick={() => action === "void" ? setAsking(true) : void act(action)}>{ACTION[action]}</button>)}</div>
        {failed && <p role="alert" className="text-sm text-bad">{failed}</p>}
      </div>}
      <div className="grid gap-5 text-sm lg:grid-cols-2">
        <div><h3 className="font-medium">Attempts</h3>{data.tries.length === 0 && <p className="mt-2 text-soft">Not started yet.</p>}
          <ol className="mt-2 space-y-2">{data.tries.map(t => <li key={t.number}>{t.number}. {t.outcome ? words(t.outcome) : "running"}{t.error && `: ${FAULT[t.error] ?? words(t.error)}`} <span className="text-soft">· {span(t.run_ms)} · worker {t.worker ?? "-"}</span></li>)}</ol></div>
        <div><h3 className="font-medium">History</h3>
          <ol className="mt-2 space-y-2">{data.history.map((h, i) => <li key={i}>{STATE[h.after] ?? words(h.after)}{h.reason && ` (${FAULT[h.reason] ?? words(h.reason)})`} <span className="text-soft">· {time(h.at)}</span></li>)}</ol></div>
      </div>
      {data.actions.length > 0 && <div className="text-sm"><h3 className="font-medium">Administrator actions</h3>
        <ul className="mt-2 space-y-2">{data.actions.map((a, i) => <li key={i} className="break-words">{a.actor}: {ACTION[a.action as keyof typeof ACTION]}. {a.reason} <span className="text-soft">· {time(a.at)}</span></li>)}</ul></div>}
    </>}
  </section>;
}

export default function SystemHealth() {
  const [params, setParams] = useSearchParams();
  const [status, setStatus] = useState("unresolved");
  const [kind, setKind] = useState("");
  const [before, setBefore] = useState<number[]>([]);
  const chosen = params.get("job");
  const { data, error, reload } = useAdmin<Overview>("execution/overview", 5000);
  const list = useAdmin<{ items: Row[]; next: number | null }>(`execution/jobs?status=${status}${kind && "&kind=" + kind}${before.length ? "&before=" + before[before.length - 1] : ""}`, 10000);
  const c = data?.checks;
  const open = (id: string | null) => setParams(id ? { job: id } : {}, { replace: true });
  const choose = (set: (v: string) => void) => (e: { target: { value: string } }) => { set(e.target.value); setBefore([]); };

  return <div className="space-y-6">
    <PageHeader title="System health" text="Code grading, workers and waiting work. Refreshes every five seconds." />
    {error && <Notice tone="bad">{error}</Notice>}
    {!data && !error && <div role="status"><span className="sr-only">Loading...</span><Placeholder className="h-64" /></div>}
    {data?.pending && <Notice tone="warn">{data.pending}</Notice>}
    {c && data && <>
      {!!data.unresolved_official && <Notice tone="warn">
        {data.unresolved_official} assessment {data.unresolved_official === 1 ? "answer" : "answers"} could not be graded because of a system fault. Repair the cause, then grade again below.</Notice>}
      <div className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-line bg-line shadow-panel xl:grid-cols-4">
        <Check name="Database" ok={c.database === "ok" && c.migrations === "ok"}>{c.database !== "ok" ? "Unavailable" : c.migrations === "ok" ? "Ready" : "Update pending"}</Check>
        <Check name="Code runner" ok={data.mode === "off" ? null : c.code_workers > 0}>{data.mode === "off" ? "Used during requests" : c.code_workers ? `${c.code_workers} ${c.code_workers === 1 ? "worker" : "workers"} ready` : "No worker can run code"}</Check>
        <Check name="Redis" ok={c.redis === "not used" ? null : c.redis === "ok"}>{c.redis === "ok" ? "Ready" : c.redis === "not used" ? "Not used" : "Unavailable, work is kept"}</Check>
        <Check name="Live updates" ok={data.mode === "off" ? null : data.live}>{data.mode === "off" ? "Not used" : data.live ? "Connected" : "Pages poll instead"}</Check>
      </div>
      <p className="text-sm text-soft">Code runs {MODE[data.mode]}. This computer uses {Math.round(data.machine.cpu)}% of its processor and {Math.round(data.machine.memory)}% of its memory.</p>
      {chosen && !data.pending && <Job key={chosen} id={chosen} close={() => open(null)} changed={() => { reload(); list.reload(); }} />}
      {!data.pending && <section className={panel}><div className="flex flex-wrap items-end gap-3"><h2 className={heading + " mr-auto max-sm:w-full"}>Jobs</h2>
        <label className="text-sm font-medium max-sm:flex-1">State<select className={field + " mt-1.5 block w-full"} value={status} onChange={choose(setStatus)}>{[["unresolved", "Unresolved"], ["open", "Waiting or running"], ["succeeded", "Finished"], ["cancelled", "Cancelled or replaced"], ["all", "All"]].map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
        <label className="text-sm font-medium max-sm:flex-1">Kind<select className={field + " mt-1.5 block w-full"} value={kind} onChange={choose(setKind)}><option value="">All</option>{Object.entries(KIND).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label></div>
        {list.error && <p role="alert" className="mt-3 text-bad">{list.error}</p>}
        {list.data?.items.length === 0 && <p className="mt-4 text-sm text-soft">{status === "unresolved" ? "Nothing needs attention." : "No jobs match."}</p>}
        <ul className="mt-4 divide-y divide-line border-t border-line empty:hidden">{list.data?.items.map(j => <li key={j.id} className="flex items-center justify-between gap-4 py-3.5 text-sm">
          <div className="min-w-0 space-y-1"><p className="flex flex-wrap items-center gap-x-3 gap-y-1"><span className="font-medium">{KIND[j.kind]}</span><Tag tone={j.can.includes("retry") ? "warn" : j.status === "succeeded" ? "good" : "neutral"}>{first(j.resolution === "void" ? "taken out of the result" : STATE[j.status] ?? words(j.status))}</Tag></p>
          <p className="text-soft">{j.error && (FAULT[j.error] ?? words(j.error)) + ", "}{j.attempts} {j.attempts === 1 ? "attempt" : "attempts"}, {time(j.accepted)}</p></div>
          <button type="button" className={buttons.small} onClick={() => open(j.id)}>Details</button></li>)}</ul>
        <div className="mt-3 flex gap-2">{before.length > 0 && <button className={button} onClick={() => setBefore(before.slice(0, -1))}>Newer</button>}
          {list.data?.next && <button className={button} onClick={() => setBefore([...before, list.data!.next!])}>Older</button>}</div></section>}
      {data.queues && <Panel aria-labelledby="work" className="overflow-hidden"><PanelHeader id="work" title="Work and times" />
        <div className="overflow-x-auto pt-2"><table className="w-full min-w-[760px] text-left text-sm tabular-nums">
          <thead className={table.head}><tr>{["Kind of work", "Waiting", "Running", "Will retry", "Unresolved", "Finished, 1 h", "Finished, 24 h", "Slowest wait, 1 h", "Slowest run, 1 h"].map(h => <th key={h} scope="col" className={table.th + " whitespace-nowrap"}>{h}</th>)}</tr></thead>
          <tbody>{(Object.keys(PART) as Part[]).map(k => { const q = data.queues![k], h = data.hour?.[k], d = data.day?.[k]; return <tr key={k} className={table.row}>
            <th scope="row" className={table.td + " font-medium"}>{PART[k]}</th>{[q.waiting, q.running, q.retrying].map((n, i) => <td key={i} className={table.td}>{n}</td>)}
            <td className={table.td + (q.unresolved ? " font-medium text-warn" : "")}>{q.unresolved}</td>{[h?.graded ?? 0, d?.graded ?? 0, span(h?.wait_ms.p95), span(h?.run_ms.p95)].map((n, i) => <td key={i} className={table.td}>{n}</td>)}</tr>; })}</tbody>
        </table></div><p className="border-t border-line px-5 py-3 text-sm text-faint">Slowest leaves out the top 5% of cases, so one unusual job does not hide the rest.</p></Panel>}
      {data.workers && <Panel aria-labelledby="workers"><PanelHeader id="workers" title="Workers of the last 24 hours" />
        {!data.workers.length && <p className="px-5 pb-5 pt-1 text-sm text-soft">No worker has reported yet.</p>}
        <ul className="divide-y divide-line px-5 pb-2 text-sm">{data.workers.map(w => <li key={w.id} className="flex flex-wrap items-center justify-between gap-x-6 gap-y-1.5 py-3.5">
          <div className="min-w-0 [overflow-wrap:anywhere]"><p className="font-medium">{w.name} <span className="font-normal text-faint">{w.id}</span></p>
            <p className="text-soft">{w.classes.map(x => PART[x as Part]).join(", ")}. Last report {time(w.beat)}</p></div>
          <Tag tone={w.alive ? w.docker === false ? "warn" : "good" : "neutral"}>{w.alive ? w.docker === false ? "Reports, but cannot reach Docker" : `${w.busy} of ${w.slots} slots busy` : w.stopped ? "Stopped normally" : "No longer reports"}</Tag></li>)}</ul></Panel>}
    </>}
  </div>;
}
