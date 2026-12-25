import { useState } from "react";
import { api } from "../../lib/api";
import { button, field, message, panel, useAdmin } from "./adminRequests";
import { RequestState } from "./AdminData";
import { useMonitoring } from "./MLSignals";

const thresholds = [
  ["interval_seconds","Background scan interval (seconds)",15,3600,5],
  ["window_days","Days per comparison window",1,90,1],
  ["minimum_sample","Minimum applications per window",10,10000,1],
  ["ks_floor","Minimum KS distance",0.01,1,0.001],
  ["performance_drop","Performance drop",0.001,1,0.001],
  ["fairness_gap","Fairness gap",0.001,1,0.001],
  ["fairness_ratio","Minimum group ratio",0.01,0.999,0.001],
] as const;
const events = [
  ["email_drift","Live score drift"],
  ["email_performance","Reviewed performance drops"],
  ["email_fairness","Reviewed fairness alerts"],
  ["email_deployment","Model verification failures"],
  ["email_recovery","Recovery after an opening email"],
] as const;
type Options = Record<typeof thresholds[number][0],number> & Record<typeof events[number][0],boolean>;
type Config = {settings:Options; defaults:Options; mail_allowed:boolean; delivery_active:boolean};

function Editor({initial}:{initial:Config}) {
  const [config,setConfig] = useState(initial);
  const [busy,setBusy] = useState(false);
  const [note,setNote] = useState("");
  const [reset,setReset] = useState(false);
  const {reload}=useMonitoring();
  const values=reset?config.defaults:config.settings;
  async function save(form:HTMLFormElement) {
    const fields=new FormData(form);
    const data={...values};
    for(const [key] of thresholds) data[key]=Number(fields.get(key));
    for(const [key] of events) data[key]=fields.has(key);
    setBusy(true);
    setNote("");
    try {
      const updated=await api.put<Config>("/admin/ml-settings",data);
      setConfig(updated);
      setReset(false);
      setNote("ML settings saved. The worker checks for changes every five seconds.");
      reload();
    } catch(e) {setNote(message(e));}
    finally {setBusy(false);}
  }
  return <form id="ml-settings" className={panel+" space-y-4"} onSubmit={e=>{e.preventDefault();void save(e.currentTarget);}}>
    <header className="flex flex-wrap items-start justify-between gap-2">
      <div>
        <h2 className="font-semibold">ML monitoring settings</h2>
        <p className="mt-1 text-sm text-slate-400">Shared by all admins. Changes apply to new checks and can open or resolve incidents.</p>
      </div>
      <span className="rounded-lg bg-slate-800 px-3 py-2 text-xs">{!config.mail_allowed?"Email locked off by server":config.delivery_active?"Email enabled":"All categories off"}</span>
    </header>
    <fieldset className="space-y-4" disabled={busy} key={String(reset)+JSON.stringify(config.settings)}>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {thresholds.map(([key,label,min,max,step])=><label key={key} className="grid min-w-0 gap-1 text-sm">
          {label}
          <input className={field+" w-full"} type="number" name={key} aria-label={label} min={min} max={max} step={step} required defaultValue={values[key]}/>
          <span className="text-xs text-slate-400">{min} – {max}{step===5?" · steps of 5":""}</span>
        </label>)}
      </div>
      <p className="text-sm text-slate-400">Use decimals for rates. A drop of 0.05 equals five percentage points. The KS cutoff also accounts for sample size. The dashboard refresh interval is separate.</p>
      <div className="rounded-xl bg-slate-950/60 p-4">
        <h3 className="font-medium">Admin email preferences</h3>
        <p className="mt-1 text-sm text-slate-400">{config.mail_allowed?"Applies to active administrators.":"Selections are saved for future use. They cannot enable delivery."} Synthetic alerts never send email.</p>
        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          {events.map(([key,label])=><label className="flex items-center gap-2 text-sm" key={key}>
            <input type="checkbox" className="accent-violet-500" name={key} defaultChecked={values[key]}/>{label}
          </label>)}
        </div>
      </div>
    </fieldset>
    <div className="flex flex-wrap items-center gap-3">
      <button className={button} disabled={busy}>{busy?"Saving…":"Save ML settings"}</button>
      <button type="button" className={button} disabled={busy} onClick={()=>{setReset(!reset);setNote(reset?"Saved settings restored.":"Defaults loaded. Save to apply.");}}>
        {reset?"Undo defaults":"Load defaults"}
      </button>
      <span role="status" className="text-sm text-violet-200">{note}</span>
    </div>
  </form>;
}

export default function MLSettings() {
  const {data,error,reload}=useAdmin<Config>("ml-settings");
  if(!data) return <RequestState error={error} reload={reload}/>;
  return <Editor initial={data}/>;
}
