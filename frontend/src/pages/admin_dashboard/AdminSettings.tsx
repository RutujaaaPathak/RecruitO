import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../../lib/api";
import { failure, heading, panel, primary, useAdmin, type Note } from "./adminRequests";
import { Notice, PageHeader, Tabs } from "../../components/system";
import { field, label } from "../../components/system/styles";
import MLSettings from "./MLSettings";
import { RequestState } from "./AdminData";
import Records from "./Records";

const sections = [["profile","My profile"],["limits","Alert limits"],["ranking","ML monitoring"],["activity","Admin activity"]] as const;
type Preferences = {report_days:number; application_limit:number; posting_limit:number};
type Settings = {name:string; email:string; preferences:Preferences};

export default function AdminSettings() {
  const {data,error,reload} = useAdmin<Settings>("settings");
  const [params,setParams] = useSearchParams();
  const view = sections.find(([id])=>id===params.get("view"))?.[0] ?? "profile";
  const [notice,setNotice] = useState<Note>();
  const [busy,setBusy] = useState(false);
  async function submit(form:HTMLFormElement, profile:boolean) {
    const values = new FormData(form);
    setBusy(true);
    setNotice(undefined);
    try {
      if (profile) {
        await api.put("/admin/profile",{name:values.get("name"),password:values.get("password")});
      } else {
        await api.put("/admin/settings",Object.fromEntries([...values.entries()].map(([k,v])=>[k,Number(v)])));
      }
      setNotice({tone:"good",text:profile?"Profile updated.":"Shared monitoring settings saved."});
      reload();
    } catch(e) { setNotice(failure(e)); }
    finally { setBusy(false); }
  }
  if (!data) return <RequestState error={error} reload={reload}/>;
  return <div className="space-y-6">
    <PageHeader title="Settings & audit" text="Your profile, alert limits and the record of admin actions."/>
    {notice && <Notice tone={notice.tone}>{notice.text}</Notice>}
    <Tabs label="Settings" items={sections} active={view} go={to=>{setNotice(undefined);setParams({view:to},{replace:true});}}/>
    {/* Hidden, not removed, so typed values survive a look at another section. */}
    <div hidden={view!=="profile"} className="max-w-2xl">
      <form className={panel+" space-y-4"} onSubmit={e=>{e.preventDefault();void submit(e.currentTarget,true);}}>
        <h2 className={heading}>My profile</h2>
        <p className="break-all text-sm text-soft">{data.email}</p>
        <label className="block"><span className={label}>Display name</span><input className={field} name="name" required maxLength={100} defaultValue={data.name}/></label>
        <label className="block"><span className={label}>Current password</span><input className={field} name="password" type="password" autoComplete="current-password" required/></label>
        <button disabled={busy} className={primary}>Update profile</button>
      </form>
    </div>
    <div hidden={view!=="limits"} className="max-w-2xl">
      <form className={panel+" space-y-4"} onSubmit={e=>{e.preventDefault();void submit(e.currentTarget,false);}}>
        <div><h2 className={heading}>Platform monitoring</h2><p className="mt-1 text-sm text-soft">Shared by all admins. An alert asks for a look and blocks nobody.</p></div>
        <label className="block"><span className={label}>Default reporting period</span><select className={field} name="report_days" defaultValue={data.preferences.report_days}>
            {[7,30,90].map(x=><option key={x} value={x}>{x} days</option>)}</select></label>
        {(["posting_limit","application_limit"] as const).map(key=><label key={key} className="block"><span className={label}>
          {key==="posting_limit"?"Alert at this many posts per company in 24 hours":"Alert at this many applications per candidate in 24 hours"}</span>
          <input className={field} type="number" required name={key} min={1} max={10000} defaultValue={data.preferences[key]}/></label>)}
        <button disabled={busy} className={primary}>Save settings</button>
      </form>
    </div>
    <div hidden={view!=="ranking"}><MLSettings/></div>
    {view==="activity" && <Records section="audit" part/>}
  </div>;
}
