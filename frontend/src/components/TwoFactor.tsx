import DeleteAccount from "./DeleteAccount";
import { useState } from "react";
import { api } from "../lib/api";
import { useAuthStore } from "../store/AuthStore";

type Session = {access_token:string; name:string; role:"company"|"user"; recovery_codes?:string[]};
const input = "block w-full rounded-xl border border-slate-500/40 bg-transparent px-3 py-3 mt-1 rc:rounded-lg rc:border-line-strong rc:py-2 rc:text-sm";
const action = "rounded-xl bg-violet-600 px-4 py-3 text-white font-medium disabled:opacity-50 rc:rounded-lg rc:bg-brand rc:py-2 rc:text-sm rc:text-on-brand";

export default function TwoFactor({enabled,remaining}:{enabled:boolean; remaining:number}) {
  const [active,setActive]=useState(enabled);
  const [key,setKey]=useState("");
  const [password,setPassword]=useState("");
  const [code,setCode]=useState("");
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [codes,setCodes]=useState<string[]>([]);
  const [left,setLeft]=useState(remaining);
  const {login,email}=useAuthStore();
  const label=active?"Disable two-factor authentication":key?"Verify and enable":"Set up authenticator";
  async function submit() {
    if (busy) return;
    setError("");
    setBusy(true);
    try {
      if (!active && !key) {
        const res=await api.post<{setup_key:string}>("/settings/2fa/setup",{password});
        setKey(res.setup_key);
      } else {
        const result=await api.post<Session>("/settings/2fa/"+(active?"disable":"confirm"),{password,code});
        login(result.access_token,result.role,result.name,email || "");
        setCodes(result.recovery_codes || []);
        setLeft(result.recovery_codes?.length || 0);
        setActive(!active);
        setPassword("");setKey("");setCode("");
      }
    } catch(e) {setError(e instanceof Error?e.message:"Could not update security.");}
    finally {setBusy(false);}
  }
  return <><section className="rounded-2xl border border-slate-500/30 p-5 space-y-4 rc:rounded-xl rc:border-line rc:bg-surface rc:shadow-panel">
    <h2 className="font-semibold text-xl rc:text-[15px] rc:tracking-normal">Two-factor authentication</h2>
    <p role="status" className="text-sm">{active?"Enabled. "+left+" recovery codes remaining.":"Off. Protect your account with an authenticator app."}</p>
    {error && <p role="alert" className="text-rose-500 rc:text-bad">{error}</p>}
    {codes.length ? <div className="space-y-3">
      <p>Save these one-time recovery codes securely now. They will not be shown again.</p>
      <ul className="font-mono grid gap-2 sm:grid-cols-2 text-sm">{codes.map(c=><li key={c}>{c}</li>)}</ul>
      <button className={action} onClick={()=>setCodes([])}>I saved my codes</button>
    </div> : <form onSubmit={e=>{e.preventDefault();void submit();}} className="space-y-4 max-w-lg">
      <label className="block rc:text-sm rc:font-medium">Current password<input type="password" autoComplete="current-password" required className={input} value={password} onChange={e=>setPassword(e.target.value)}/></label>
      {key && <div className="space-y-2 text-sm">
        <p>In your authenticator app, choose manual setup. Add RecruitO ({email}) as a time-based account with this private key. Enter the six-digit code within 10 minutes.</p>
        <code className="block break-all select-all bg-violet-500/15 rounded-lg p-3 rc:bg-brand-tint">{key}</code>
      </div>}
      {(key || active) && <label className="block">{active?"Fresh authenticator code or recovery code":"Authenticator code"}
        <input required autoComplete="one-time-code" maxLength={32} className={input} value={code} onChange={e=>setCode(e.target.value)}/></label>}
      <div className="flex flex-wrap gap-3">
        <button className={action} disabled={busy}>{busy?"Checking...":label}</button>
        {key && <button type="button" disabled={busy} onClick={()=>{setKey("");setPassword("");setCode("");setError("");}}>Cancel setup</button>}
      </div>
    </form>}
  </section>
    {!key && !codes.length && <DeleteAccount enabled={active}/>}
  </>;
}
