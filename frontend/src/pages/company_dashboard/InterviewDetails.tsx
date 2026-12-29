import { useState } from "react";
import { api } from "../../lib/api";
import { Facts, Notice } from "../../components/system";
import { Modal } from "../../components/system/Modal";
import { button, field, label } from "../../components/system/styles";

interface ApiInterview {
  version: number;
  round_number: number;
  response: string;
  id: number;
  application_id: number;
  job_id: number;
  user_id: number;
  scheduled_at: string | null;
  status: string;
  notes: string | null;
  score: number | null;
  interview_preferences?: {
    warnings:number; max_warnings:number; duration:number; auto_terminate:boolean;
    min_score:number; mode:string; technical_rating?:number; communication_rating?:number;
  };
  created_at: string;
  job_title: string | null;
  company_name: string | null;
  applicant_name: string | null;
  applicant_email: string | null;
  applicant_phone: string | null;
}

interface Props {
  interview: ApiInterview;
  onClose: () => void;
  onUpdated: () => void;
}

export default function InterviewDetails({
  interview,
  onClose,
  onUpdated,
}: Props) {
  const [notes, setNotes] = useState(interview.notes || "");
  const [status, setStatus] = useState(interview.status);
  const policy=interview.interview_preferences;
  const [technical,setTechnical]=useState(String(policy?.technical_rating ?? ""));
  const [communication,setCommunication]=useState(String(policy?.communication_rating ?? ""));
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);

  async function issueWarning() {
    if (!window.confirm(policy?.auto_terminate && policy.warnings+1>=policy.max_warnings
        ? "Issue the final warning and cancel this interview?" : "Issue a warning and notify the candidate?")) return;
    setSaving(true);
    try {
      await api.post("/settings/interviews/"+interview.id+"/warning");
      onUpdated();
    } catch(e) {setMessage({type:"error",text:e instanceof Error?e.message:"Unable to issue warning."});}
    finally {setSaving(false);}
  }
  const handleSave = async () => {
    if (!!technical !== !!communication) {
      setMessage({type:"error",text:"Enter both ratings or leave both empty."});
      return;
    }
    setSaving(true);
    setMessage(null);
    try {
      await api.put(`/interviews/${interview.id}`, {
        notes,
        version: interview.version,
        status,
        ...(technical && communication ? {technical_rating:Number(technical),communication_rating:Number(communication)} : {}),
      });
      setMessage({ type: "success", text: "Interview updated!" });
      setTimeout(() => {
        onUpdated();
      }, 800);
    } catch (e) {
      setMessage({
        type: "error",
        text: e instanceof Error ? e.message : "Failed to update",
      });
    } finally {
      setSaving(false);
    }
  };

  const handleCancel = async () => {
    setSaving(true);
    setMessage(null);
    try {
      await api.put(`/interviews/${interview.id}`, {
        status: "cancelled",
        version: interview.version,
      });
      setMessage({ type: "success", text: "Interview cancelled." });
      setTimeout(() => onUpdated(), 800);
    } catch (e) {
      setMessage({
        type: "error",
        text: e instanceof Error ? e.message : "Failed to cancel",
      });
    } finally {
      setSaving(false);
    }
  };

  const formatDate = (d: string | null) => {
    if (!d) return "Not scheduled";
    const date = new Date(d);
    return date.toLocaleString(undefined, { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" });
  };

  return (
    <Modal title="Interview Details" size="lg" closeLabel="Close" busy={saving} onClose={onClose} footer={<>
      <button type="button" onClick={handleCancel} disabled={saving || status === "cancelled"} className={button.dangerOutline}>Cancel Interview</button>
      <button type="button" onClick={handleSave} disabled={saving} className={button.primary}>{saving ? "Saving..." : "Save Changes"}</button>
    </>}>
      {message && <Notice tone={message.type === "success" ? "good" : "bad"}>{message.text}</Notice>}

      <Facts className="lg:grid-cols-2" items={[
        ["Candidate", interview.applicant_name || "Unknown"],
        ["Job", interview.job_title || "Untitled Job"],
        ["Email", interview.applicant_email || "Not provided"],
        ["Phone", interview.applicant_phone || "Not provided"],
        ["Scheduled", formatDate(interview.scheduled_at)],
      ]} />

      <label className="block"><span className={label}>Status</span>
        <select value={status} onChange={(e) => setStatus(e.target.value)} className={field}>
          <option value="scheduled">Scheduled</option>
          <option value="completed">Completed</option>
          <option value="cancelled">Cancelled</option>
        </select>
      </label>

      {policy && <section className="space-y-3 rounded-lg bg-sunken p-4 text-sm">
        <p>{policy.duration} minutes · {policy.mode} · Pass at {policy.min_score}/10</p>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p>Warnings {policy.warnings}/{policy.max_warnings}{policy.auto_terminate?" · Final warning cancels interview":""}</p>
          {interview.status==="scheduled" && <button type="button" disabled={saving || policy.warnings>=policy.max_warnings} className={button.small} onClick={()=>void issueWarning()}>Issue warning</button>}
        </div>
        <div className="grid grid-cols-2 gap-3">
          <label><span className={label}>Technical /10</span><input className={field} type="number" min="0" max="10" value={technical} onChange={e=>setTechnical(e.target.value)}/></label>
          <label><span className={label}>Communication /10</span><input className={field} type="number" min="0" max="10" value={communication} onChange={e=>setCommunication(e.target.value)}/></label>
        </div>
        {interview.score!=null && <p>Saved score {interview.score}/10 · {interview.score>=policy.min_score?"Passed":"Below threshold"}</p>}
      </section>}

      <label className="block"><span className={label}>HR Notes</span>
        <textarea value={notes} onChange={(e) => setNotes(e.target.value)} className={field} placeholder="Write internal notes..." rows={4} /></label>
    </Modal>
  );
}
