import { useState } from "react";
import { api } from "../../lib/api";
import { button, field, message, panel, useAdmin } from "./adminRequests";
import MLSettings from "./MLSettings";
import { RequestState } from "./AdminData";
import Records from "./Records";

type Preferences = {report_days:number; application_limit:number; posting_limit:number};
type Settings = {name:string; email:string; preferences:Preferences};

export default function AdminSettings() {
  const {data,error,reload} = useAdmin<Settings>("settings");
  const [notice,setNotice] = useState("");
  const [busy,setBusy] = useState(false);
  async function submit(form:HTMLFormElement, profile:boolean) {
    const values = new FormData(form);
    setBusy(true);
    setNotice("");
    try {
      if (profile) {
        await api.put("/admin/profile",{name:values.get("name"),password:values.get("password")});
      } else {
        await api.put("/admin/settings",Object.fromEntries([...values.entries()].map(([k,v])=>[k,Number(v)])));
      }
      setNotice(profile?"Profile updated.":"Shared monitoring settings saved.");
      reload();
    } catch(e) { setNotice(message(e)); }
    finally { setBusy(false); }
  }
  if (!data) return <RequestState error={error} reload={reload}/>;
  return <div className="space-y-6">
    <h1 className="text-2xl font-semibold">Settings & audit</h1>
    {notice && <p role="status" className="text-violet-200">{notice}</p>}
    <div className="grid gap-4 xl:grid-cols-2">
      <form className={panel+" space-y-4"} onSubmit={e=>{e.preventDefault();void submit(e.currentTarget,true);}}>
        <h2 className="font-semibold">My profile</h2>
        <p className="text-slate-400 break-all">{data.email}</p>
        <label className="grid gap-2 text-sm">Display name<input className={field} name="name" required maxLength={100} defaultValue={data.name}/></label>
        <label className="grid gap-2 text-sm">Current password<input className={field} name="password" type="password" autoComplete="current-password" required/></label>
        <button disabled={busy} className={button}>Update profile</button>
      </form>
      <form className={panel+" space-y-4"} onSubmit={e=>{e.preventDefault();void submit(e.currentTarget,false);}}>
        <h2 className="font-semibold">Platform monitoring</h2>
        <label className="grid gap-2 text-sm">Default reporting period
          <select className={field} name="report_days" defaultValue={data.preferences.report_days}>
            {[7,30,90].map(x=><option key={x} value={x}>{x} days</option>)}</select></label>
        {(["posting_limit","application_limit"] as const).map(key=><label key={key} className="grid gap-2 text-sm">
          {key==="posting_limit"?"Alert at this many posts per company in 24 hours":"Alert at this many applications per candidate in 24 hours"}
          <input className={field} type="number" required name={key} min={1} max={10000} defaultValue={data.preferences[key]}/></label>)}
        <button disabled={busy} className={button}>Save settings</button>
      </form>
    </div>
    <MLSettings/>
    <Records section="audit"/>
  </div>;
}
