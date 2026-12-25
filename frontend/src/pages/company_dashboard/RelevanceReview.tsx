// RecruitO ranking
import { useState } from "react";
import { api } from "../../lib/api";
import JobRanking from "./JobRanking";

type Entry = {
  application_id: number; revision: number; evidence_hash: string;
  has_document: boolean; stale: boolean; reason: string | null;
  matched: string[]; missing: string[]; projects: string[]; certifications: string[];
  experience: number | null; skills: string[];
};
const reasons: Record<string, string> = {
  skills: "Relevant — required skills demonstrated",
  project: "Relevant — project evidence",
  experience: "Relevant — applicable experience",
  skill_mismatch: "Not relevant — different skill set",
  scope_mismatch: "Not relevant — different work scope",
  insufficient: "Insufficient evidence — skip training",
  retract: "Retract previous review",
};

function reviewed(x: Entry) {
  return !!x.reason && x.reason !== "retract";
}

export default function RelevanceReview({jobId}: {jobId: number}) {
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<Entry[]>([]);
  const [index, setIndex] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [reason, setReason] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [message, setMessage] = useState("");
  const url = `/jobs/${jobId}/reviews`;
  const current = items[index];
  const count = items.filter(reviewed).length;
  const binary = reason && !["insufficient","retract"].includes(reason);
  function move(i:number) {
    setIndex(i);
    setReason("");
    setConfirmed(false);
    setMessage("");
    setError("");
  }
  async function load() {
    setBusy(true);
    setOpen(true);
    setItems([]);
    move(0);
    try {
      const result = await api.get<{items:Entry[]}>(url);
      setItems(result.items);
      move(Math.max(0,result.items.findIndex(x => !reviewed(x))));
    } catch { setError("Could not load reviews. Refresh to retry."); }
    finally { setBusy(false); }
  }
  async function save() {
    setBusy(true);
    setError("");
    try {
      const update = await api.post<{revision:number;reason:string}>(url + "/" + current.application_id, {
        evidence_hash:current.evidence_hash, revision:current.revision, reason, independent:confirmed,
      });
      const list = items.map(x => x === current ? {...x,...update,stale:false} : x);
      setItems(list);
      const next = list.findIndex((x,i) => i !== index && !reviewed(x));
      move(next >= 0 ? next : index);
      setMessage(reason === "retract" ? "Review retracted." : "Review saved.");
    } catch { setError("Review not confirmed. Refresh to check for changed evidence or another edit."); }
    finally { setBusy(false); }
  }
  return <>
    <section className="mx-auto my-6 max-w-6xl rounded-2xl border border-slate-200 bg-white p-5 text-slate-900 dark:border-slate-700 dark:bg-slate-900 dark:text-white">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold">Job relevance review</h2>
          <p className="mt-1 text-sm opacity-80">Review before ranking. Your labels support future training and never change hiring status.</p>
        </div>
        <div className="flex gap-3">
          <button type="button" className="rounded-lg bg-indigo-600 px-4 py-2 text-white" disabled={busy} onClick={load}>
            {open ? "Refresh reviews" : "Review applicants"}</button>
          {open && <button type="button" disabled={busy} onClick={() => { setOpen(false); setItems([]); }}>Close</button>}
        </div>
      </div>
      {open && <div className="mt-4 space-y-4 text-sm">
        <p>Only new applications with shared profiles appear. Use job requirements alone. Missing keywords do not establish a mismatch. Skip uncertain cases or anyone whose scores you have seen.</p>
        <p role="status">{busy ? "Working…" : message}</p>
        {error && <p role="alert">{error}</p>}
        {!busy && !error && !items.length && <p>No eligible applications for review.</p>}
        {current && <>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <strong>{count} of {items.length} reviewed</strong>
            <select aria-label="Choose review" className="max-w-full rounded-lg border p-2 dark:bg-slate-800" disabled={busy} value={index} onChange={e=>move(Number(e.target.value))}>
              {items.map((x,i)=><option key={x.application_id} value={i}>Applicant {i+1} · {reviewed(x) ? "Reviewed" : "Pending"}</option>)}
            </select>
          </div>
          <div className="grid gap-3 rounded-xl bg-slate-50 p-4 sm:grid-cols-2 dark:bg-slate-800">
            {!current.has_document && <p>No application-time resume available.</p>}
            <p>Recorded skills · {current.skills.join(", ") || "None identified"}</p>
            <p>Required skills found · {current.matched.join(", ") || "None identified"}</p>
            <p>Requirements to verify · {current.missing.join(", ") || "None identified"}</p>
            <p>Project skills · {current.projects.join(", ") || "Unknown"}</p>
            <p>Certification mentions · {current.certifications.join(", ") || "Unknown"}</p>
            <p>Experience against requirement · {current.experience == null ? "Unknown" : Math.round(100*current.experience)+"% (estimated)"}</p>
          </div>
          {current.stale && <p>Evidence changed. Review again before using this label.</p>}
          {current.reason && <p>Last choice · {reasons[current.reason]}</p>}
          <fieldset disabled={busy} className="space-y-3">
            <legend className="font-semibold">How relevant is the evidence to this job?</legend>
            {Object.entries(reasons).map(([key,label])=>{
              if (key==="retract" && (!current.revision || current.reason==="retract")) return null;
              if ((!current.has_document || !(current.skills.length || current.matched.length)) && !["insufficient","retract"].includes(key)) return null;
              if (key==="skills" && !current.matched.length) return null;
              if (key==="experience" && current.experience==null || key==="project" && !current.projects.length) return null;
              return <label className="flex items-center gap-2" key={key}>
                <input type="radio" name="relevance" checked={reason===key} onChange={()=>{setReason(key);setConfirmed(false);setMessage("");}}/>{label}
              </label>;
            })}
            {binary && <label className="flex gap-2">
              <input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/>
              I reviewed the evidence independently, without scores or hiring outcomes.
            </label>}
            <button type="button" onClick={save} disabled={!reason || (!!binary && !confirmed)}
              className="rounded-lg bg-indigo-600 px-4 py-2 text-white disabled:opacity-50">Save review</button>
          </fieldset>
        </>}
      </div>}
    </section>
    {!open && <JobRanking jobId={jobId}/>}
  </>;
}
