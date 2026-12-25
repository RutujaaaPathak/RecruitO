import { useState } from "react";
import { Database, Play, RefreshCw } from "lucide-react";
import { api } from "../../lib/api";
import { button, field, message, panel, useAdmin } from "./adminRequests";
import { RequestState } from "./AdminData";

type Counts = Record<string,number>;
type Report = {
  application_status:Counts; accepted_fraction:number|null; open_jobs:number; open_vacancies:number;
  open_jobs_per_skill:Counts; missing_skill_pairs:Counts; quality:Counts;
  performance:Record<string,{records:number;completed:number;scored:number;mean_pct:number|null}>;
  observed_stages:Record<string,{transitions:number;mean_observed_hours:number}>;
};
type Snapshot = {id:number;started:string;report:Report;manifest:{
  revision:string;snapshot:string;changes:Counts;datasets:Record<string,{rows:number;sha256:string}>;
  application_blocks:{read:number;reused:number};
}};
type Data = {origin:string;alerts:string[];total:number;selected:Snapshot|null;
  worker:{minutes:number;queued:boolean;running:number|null;due:number|null;checked:number|null};
  items:{id:number;status:string;started:string;elapsed_ms:number;error:string|null;changed:number|null}[]};
const periods = [[0,"Manual only"],[5,"Every 5 minutes"],[15,"Every 15 minutes"],[60,"Hourly"],[360,"Every 6 hours"],[1440,"Daily"]] as const;
const when = (value:number|null) => value ? new Date(value*1000).toLocaleString() : "—";
const title = "font-semibold tracking-tight";
function Bars({label,values}:{label:string;values:Counts}){
  const rows=Object.entries(values).sort((a,b)=>b[1]-a[1]).slice(0,8);
  return <section className={panel+" min-w-0"}>
    <h3 className={title}>{label}</h3>
    {!rows.length && <p className="mt-3 text-sm text-slate-400">No observations in this version.</p>}
    {rows.map(([name,count])=><div key={name} className="mt-3">
      <div className="flex justify-between gap-2 text-sm"><span className="break-all">{name}</span><span>{count.toLocaleString()}</span></div>
      <div className="mt-1 h-1.5 rounded bg-slate-800"><div className="h-full rounded bg-violet-400" style={{width:100*count/Math.max(1,rows[0][1])+"%"}}/></div>
    </div>)}
  </section>;
}

function Analytics({snapshot:s}:{snapshot:Snapshot}){
  const r=s.report, m=s.manifest;
  const cards=[
    ["Applications",m.datasets.applications.rows.toLocaleString()],
    ["Accepted share",r.accepted_fraction===null?"—":(r.accepted_fraction*100).toLocaleString(undefined,{maximumFractionDigits:3})+"%"],
    ["Open jobs",r.open_jobs.toLocaleString()],["Open vacancies",r.open_vacancies.toLocaleString()]
  ];
  return <>
    <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">{cards.map(([label,value])=>
      <div className={panel} key={label}><p className="text-xs text-slate-400">{label}</p><p className="mt-1 text-2xl font-semibold">{value}</p></div>)}</div>
    <div className="grid gap-3 xl:grid-cols-3">
      <Bars label="Application status" values={r.application_status}/>
      <Bars label="Open jobs by skill" values={r.open_jobs_per_skill}/>
      <Bars label="Skill gaps by application" values={r.missing_skill_pairs}/>
    </div>
    <p className="text-xs text-slate-400">Top eight categories by count. Gaps compare declared skills with job requirements and exclude unknown comparisons.</p>
    <section className={panel}>
      <h3 className={title}>Assessment and interview performance</h3>
      {Object.entries(r.performance).map(([name,v])=><div key={name} className="mt-3 flex flex-wrap justify-between gap-2 border-t border-white/10 pt-3 text-sm">
        <span className="capitalize">{name.replace("/"," · ").replace(/_/g," ")}</span>
        <span className="text-slate-300">{v.completed ?? 0}/{v.records} completed · {v.scored ?? 0} scored · {v.mean_pct===null?"No mean":v.mean_pct+"% mean"}</span>
      </div>)}
      {!Object.keys(r.performance).length && <p className="mt-2 text-sm text-slate-400">No attempts recorded.</p>}
      <p className="mt-3 text-xs text-slate-400">Company results count sections. Only scored completions contribute to averages.</p>
    </section>
    <section className={panel}>
      <h3 className={title}>Observed stage duration</h3>
      <p className="mt-1 text-xs text-slate-400">Mean time between observed transitions. Earlier history and changes between runs are unknown.</p>
      {Object.entries(r.observed_stages).map(([name,v])=><div key={name} className="mt-3 flex flex-wrap justify-between gap-2 text-sm">
        <span className="break-all">{name}</span><span>{v.mean_observed_hours.toLocaleString()} h · {v.transitions} transitions</span></div>)}
      {!Object.keys(r.observed_stages).length && <p className="mt-3 text-sm">No transitions observed yet.</p>}
    </section>
    <details className={panel}>
      <summary className="cursor-pointer font-semibold">Dataset lineage · run #{s.id}</summary>
      <p className="my-3 break-all text-xs text-slate-400">Database {m.revision} · Snapshot {m.snapshot}</p>
      {Object.entries(m.datasets).map(([name,v])=><div key={name} className="mt-3">
        <div className="flex flex-wrap justify-between gap-2 text-sm"><span className="capitalize">{name}</span><span>{v.rows} rows · {m.changes[name]??0} changes</span></div>
        <p className="break-all font-mono text-xs text-slate-400">{v.sha256}</p>
      </div>)}
      <p className="mt-3 text-xs text-slate-400">Application blocks · {m.application_blocks.read} read · {m.application_blocks.reused} reused</p>
    </details>
  </>;
}

export default function DataPlatform(){
  const [page,setPage]=useState(1), [run,setRun]=useState<number|null>(null);
  const [period,setPeriod]=useState<number|null>(null),[busy,setBusy]=useState(false),[note,setNote]=useState("");
  const {data,error,reload}=useAdmin<Data>("data-platform?page="+page+(run?"&run="+run:""),5000);
  async function act(minutes:number|null){
    setBusy(true);setNote("");
    try{
      if(minutes===null){
        await api.post("/admin/data-platform/run");
        setRun(null);setPage(1);setNote("Run queued. Results refresh automatically.");
      }else{
        await api.put("/admin/data-platform/schedule",{minutes});
        setPeriod(null);setNote("Schedule saved.");
      }
      reload();
    }catch(e){setNote(message(e));}finally{setBusy(false);}
  }
  if(!data)return <RequestState error={error} reload={reload}/>;
  const w=data.worker,s=data.selected;
  return <main className="min-w-0 space-y-4">
    <header className="flex flex-wrap items-center justify-between gap-3">
      <div><h1 className="flex items-center gap-2 text-2xl font-bold"><Database className="text-violet-300"/>Data platform</h1>
        <p className="mt-1 text-sm text-slate-400 capitalize">{data.origin} · Recruitment datasets</p></div>
      <button className={button} onClick={reload}><RefreshCw size={15} className="mr-1 inline"/> Refresh</button>
    </header>
    <section className={panel}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className={title}>Pipeline · {w.running?"Running":w.queued?"Queued":w.minutes?"Scheduled":"Manual"}</h2>
        <button className={button} disabled={busy||w.queued||!!w.running} onClick={()=>act(null)}><Play size={15} className="mr-1 inline"/>Run now</button>
      </div>
      <p className="my-3 text-sm text-slate-300">Last worker check {when(w.checked)} · Next scheduled run {when(w.due)}</p>
      <div className="flex flex-wrap gap-2">
        <select aria-label="ETL frequency" className={field} value={period??w.minutes} onChange={e=>setPeriod(Number(e.target.value))}>
          {periods.map(([n,label])=><option value={n} key={n}>{label}</option>)}
        </select>
        <button className={button} disabled={busy||period===null||period===w.minutes} onClick={()=>act(period)}>Save schedule</button>
      </div>
      <p className="mt-3 text-xs text-slate-400">Runs store pseudonymous history on this backend host. Scheduling continues while the backend runs, even with the dashboard closed. Manual only stops future scheduled runs.</p>
      <div role="status" className="mt-2 text-sm text-violet-200">{note}</div>
    </section>
    <section className={panel} aria-live="polite">
      <h2 className={title}>Current quality and pipeline alerts</h2>
      {data.alerts.map(a=><p key={a} className="mt-2 text-sm text-amber-300">{a}</p>)}
      {!data.alerts.length&&<p className="mt-2 text-sm text-slate-300">{s?"No current alerts.":"Waiting for the first successful run."}</p>}
    </section>
    <section className={panel}>
      <h2 className={title}>Run history · {data.total}</h2>
      {data.items.map(i=><div key={i.id} className="mt-2 flex flex-wrap items-center justify-between gap-2 border-t border-white/10 pt-2 text-sm">
        <span>#{i.id} · {new Date(i.started).toLocaleString()}</span>
        <span className={i.error?"text-rose-300":"text-slate-300"}>{i.error?"Failed · "+i.error:(i.changed??0)+" changes"} · {i.elapsed_ms} ms</span>
        {i.status==="ok"&&<button className={button} onClick={()=>setRun(i.id)}>View #{i.id}</button>}
      </div>)}
      {data.total>10&&<div className="mt-3 flex gap-3"><button className={button} disabled={page===1} onClick={()=>setPage(page-1)}>Previous</button>
        <button className={button} disabled={page*10>=data.total} onClick={()=>setPage(page+1)}>Next</button></div>}
    </section>
    {s&&<><div className="flex flex-wrap items-center justify-between gap-2"><h2 className={title}>{run?"Historical":"Latest successful"} run #{s.id}</h2>
      {run&&<button className={button} onClick={()=>setRun(null)}>Back to latest</button>}</div>
      {run&&Object.entries(s.report.quality).filter(([,v])=>v>0).map(([name,v])=><p className="text-sm text-amber-300" key={name}>{name.replace(/_/g," ")} · {v}</p>)}
      <Analytics snapshot={s}/></>}
  </main>;
}
