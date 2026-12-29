import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { useAuthStore } from "../store/AuthStore";

const field = "block w-full mt-1 p-3 bg-transparent border border-slate-400/50 rounded-lg rc:border-line-strong";
const danger = "rounded-xl bg-red-700 px-4 py-3 text-white font-medium hover:bg-red-800 disabled:opacity-50 rc:rounded-lg rc:py-2 rc:text-sm";

export default function DeleteAccount({enabled}: {enabled:boolean}) {
  const {email,role,logout} = useAuthStore();
  const navigate = useNavigate();
  const [open,setOpen] = useState(false);
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState("");
  const [confirmation,setConfirmation] = useState("");
  const company = role === "company";

  async function remove(form: HTMLFormElement) {
    if (busy || !enabled || confirmation !== "DELETE") return;
    const data = new FormData(form);
    setBusy(true);
    setError("");
    try {
      const result = await api.post<{deleted:boolean}>("/settings/delete-account", {
        password:data.get("password"), code:data.get("code"), confirmation
      });
      if (!result.deleted) throw new Error("Deletion was not confirmed.");
      form.reset();
      // ProtectedRoute can redirect before the sign-in route receives navigation state.
      try { sessionStorage.setItem("recruito.accountClosed","1"); } catch { /* storage unavailable */ }
      logout();
      navigate("/signin", {replace:true,state:{accountDeleted:true}});
    } catch(e) {
      setError(e instanceof Error ? e.message : "Unable to confirm deletion.");
      form.reset();
      setConfirmation("");
    } finally {setBusy(false);}
  }

  return <section aria-label="Account deletion" className="mt-6 space-y-4 rounded-2xl border border-red-500/40 p-5 rc:rounded-xl rc:border-bad/25 rc:bg-surface">
    <h2 className="font-semibold text-xl rc:text-[15px] rc:tracking-normal">Delete account</h2>
    <p className="text-sm break-words">This permanently closes {email}, signs you out everywhere and removes identifying details from your account profile. You cannot undo it.</p>
    <p className="text-sm">{company
      ? "Your company profile is anonymized. Open jobs and published assessments close. Existing applications, interviews and results remain on record."
      : "RecruitO retains linked history, including applications, uploaded resumes, messages and assessment records. Employers lose access to your shared profile details."}</p>
    {!enabled ? <p className="text-sm font-semibold">Set up two-factor authentication above before deleting your account.</p>
      : !open ? <button type="button" className={danger} onClick={()=>setOpen(true)}>Delete my account</button>
      : <form className="space-y-4 max-w-lg" onSubmit={e=>{e.preventDefault();void remove(e.currentTarget);}}>
        <fieldset disabled={busy} className="space-y-4">
          <label className="block">Current password<input name="password" autoComplete="current-password" type="password" required className={field}/></label>
          <label className="block">Fresh authenticator code or unused recovery code<input name="code" autoComplete="one-time-code" maxLength={32} required className={field}/></label>
          <label className="block">Type DELETE to confirm<input autoComplete="off" required value={confirmation} onChange={e=>setConfirmation(e.target.value)} className={field}/></label>
          {error && <p role="alert" className="font-medium">{error}</p>}
          <div className="flex flex-wrap gap-3">
            <button type="button" className="rounded-xl border px-4 py-3 rc:rounded-lg" onClick={()=>{setOpen(false);setConfirmation("");setError("");}}>Cancel</button>
            <button type="submit" disabled={busy || confirmation!=="DELETE"} className={danger}>{busy?"Deleting...":"Permanently delete account"}</button>
          </div>
        </fieldset>
      </form>}
  </section>;
}
