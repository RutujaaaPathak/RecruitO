import { useRef, useState } from "react";
import { Play, RefreshCw, TriangleAlert } from "lucide-react";
import { api } from "../../lib/api";
import { button, field, panel, useAdmin, failure, heading, primary, when as time, type Note } from "./adminRequests";
import { Facts, Notice, PageHeader, Panel, PanelHeader, Tag } from "../../components/system";
import { button as buttons } from "../../components/system/styles";
import { Bars } from "../../components/system/charts";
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
const when = (value:number|null, none:string) => value ? time(value*1000) : none;
const first = (s:string) => s.charAt(0).toUpperCase()+s.slice(1);
function Top({label,values}:{label:string;values:Counts}){
  const rows=Object.entries(values).sort((a,b)=>b[1]-a[1]).slice(0,8);
  return <section className={panel+" min-w-0 [overflow-wrap:anywhere]"}>
    <h3 className={heading+" mb-4"}>{label}</h3>
    {rows.length ? <Bars rows={rows.map(([name,value])=>({name:first(name),value}))}/> : <p className="text-sm text-soft">Nothing to show in this version.</p>}
  </section>;
}

function Analytics({snapshot:s}:{snapshot:Snapshot}){
  const r=s.report, m=s.manifest;
  const cards=[
    ["Applications",m.datasets.applications.rows.toLocaleString()],
    ["Accepted share",r.accepted_fraction===null?"None":(r.accepted_fraction*100).toLocaleString(undefined,{maximumFractionDigits:3})+"%"],
    ["Open jobs",r.open_jobs.toLocaleString()],["Open vacancies",r.open_vacancies.toLocaleString()]
  ];
  return <>
    <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-line bg-line shadow-panel xl:grid-cols-4">{cards.map(([label,value])=>
      <div className="bg-surface p-4 sm:p-5" key={label}><dt className="text-sm text-soft">{label}</dt><dd className="mt-2 text-[28px] font-semibold leading-none tracking-[-0.03em] tabular-nums">{value}</dd></div>)}</dl>
    <div className="grid items-start gap-6 xl:grid-cols-3">
      <Top label="Application status" values={r.application_status}/>
      <Top label="Open jobs by skill" values={r.open_jobs_per_skill}/>
      <Top label="Skill gaps by application" values={r.missing_skill_pairs}/>
    </div>
    <p className="text-sm text-faint">The eight largest groups are shown. Gaps compare declared skills with job requirements and exclude unknown comparisons.</p>
    <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 xl:grid-cols-2">
      <section className={panel}>
        <h3 className={heading}>Assessment and interview performance</h3>
        <p className="mt-1 text-sm text-faint">Company results count sections. Only scored attempts count toward the average.</p>
        <ul className="mt-3 divide-y divide-line text-sm">{Object.entries(r.performance).map(([name,v])=><li key={name} className="flex flex-wrap justify-between gap-x-4 gap-y-0.5 py-3">
          <span className="font-medium">{first(name.replace("/",": ").replace(/_/g," ").replace(/mcq/i,"MCQ"))}</span>
          <span className="text-soft">{v.completed ?? 0} of {v.records} completed, {v.scored ?? 0} scored, {v.mean_pct===null?"no average yet":"average "+v.mean_pct+"%"}</span></li>)}</ul>
        {!Object.keys(r.performance).length && <p className="text-sm text-soft">No attempts recorded.</p>}
      </section>
      <section className={panel}>
        <h3 className={heading}>Observed stage duration</h3>
        <p className="mt-1 text-sm text-faint">Average time between two stages, as far as the runs could see. Changes between runs are unknown.</p>
        <ul className="mt-3 divide-y divide-line text-sm">{Object.entries(r.observed_stages).map(([name,v])=><li key={name} className="flex flex-wrap justify-between gap-x-4 gap-y-0.5 py-3">
          <span className="font-medium [overflow-wrap:anywhere]">{first(name)}</span><span className="text-soft">{v.mean_observed_hours.toLocaleString()} hours, {v.transitions} {v.transitions===1?"move":"moves"}</span></li>)}</ul>
        {!Object.keys(r.observed_stages).length && <p className="text-sm text-soft">No moves observed yet.</p>}
      </section>
    </div>
    <details className={panel}>
      <summary className="cursor-pointer text-[15px] font-semibold">Dataset lineage, run #{s.id}</summary>
      <p className="my-3 break-all text-sm text-soft">Database {m.revision}, snapshot {m.snapshot}</p>
      {Object.entries(m.datasets).map(([name,v])=><div key={name} className="mt-3">
        <div className="flex flex-wrap justify-between gap-2 text-sm"><span className="capitalize">{name}</span><span>{v.rows.toLocaleString()} rows, {m.changes[name]??0} changes</span></div>
        <p className="break-all font-mono text-xs text-soft">{v.sha256}</p>
      </div>)}
      <p className="mt-3 text-sm text-soft">Application blocks: {m.application_blocks.read} read, {m.application_blocks.reused} reused</p>
    </details>
  </>;
}

export default function DataPlatform(){
  const result=useRef<HTMLDivElement>(null);
  const [page,setPage]=useState(1), [run,setRun]=useState<number|null>(null);
  const [period,setPeriod]=useState<number|null>(null),[busy,setBusy]=useState(false),[note,setNote]=useState<Note>();
  const {data,error,reload}=useAdmin<Data>("data-platform?page="+page+(run?"&run="+run:""),5000);
  async function act(minutes:number|null){
    setBusy(true);setNote(undefined);
    try{
      if(minutes===null){
        await api.post("/admin/data-platform/run");
        setRun(null);setPage(1);setNote({tone:"good",text:"Run queued. Results refresh automatically."});
      }else{
        await api.put("/admin/data-platform/schedule",{minutes});
        setPeriod(null);setNote({tone:"good",text:"Schedule saved."});
      }
      reload();
    }catch(e){setNote(failure(e));}finally{setBusy(false);}
  }
  if(!data)return <RequestState error={error} reload={reload}/>;
  const w=data.worker,s=data.selected;
  const quality=run&&s?Object.entries(s.report.quality).filter(([,v])=>v>0):[];
  return <div className="min-w-0 space-y-6">
    <PageHeader title="Data platform" text={`Recruitment data prepared for reports, from ${data.origin} records.`}>
      <button type="button" className={button} onClick={reload}><RefreshCw size={16} aria-hidden/>Refresh</button>
      <button type="button" className={primary} disabled={busy||w.queued||!!w.running} onClick={()=>act(null)}><Play size={15} aria-hidden/>Run now</button>
    </PageHeader>
    {note&&<Notice tone={note.tone}>{note.text}</Notice>}
    <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
      <Panel aria-labelledby="pipeline"><PanelHeader id="pipeline" title="Pipeline"><Tag tone={w.running?"info":w.queued?"brand":w.minutes?"good":"neutral"}>{w.running?"Running":w.queued?"Queued":w.minutes?"Scheduled":"Manual"}</Tag></PanelHeader>
        <div className="space-y-4 px-5 pb-5 pt-2">
          <Facts className="lg:grid-cols-2" items={[["Last worker check",when(w.checked,"Not yet")],["Next scheduled run",when(w.due,"None planned")]]}/>
          <div className="flex flex-wrap items-end gap-2">
            <select aria-label="ETL frequency" className={field} value={period??w.minutes} onChange={e=>setPeriod(Number(e.target.value))}>
              {periods.map(([n,label])=><option value={n} key={n}>{label}</option>)}
            </select>
            <button type="button" className={button} disabled={busy||period===null||period===w.minutes} onClick={()=>act(period)}>Save schedule</button>
          </div>
          <p className="max-w-[75ch] text-sm text-faint">Runs keep history without names on the server. The schedule works while the server runs, even when this page is closed. “Manual only” stops future scheduled runs.</p>
        </div></Panel>
      <Panel aria-labelledby="quality" aria-live="polite"><PanelHeader id="quality" title="Current quality and pipeline alerts"/>
        <ul className="divide-y divide-line px-5 pb-3 text-sm">{data.alerts.map(a=><li key={a} className="flex gap-3 py-2.5"><TriangleAlert size={16} aria-hidden className="mt-0.5 shrink-0 text-warn"/>{a}</li>)}</ul>
        {!data.alerts.length&&<p className="px-5 pb-5 text-sm text-soft">{s?"No current alerts.":"Waiting for the first successful run."}</p>}
      </Panel>
    </div>
    {s&&<><div ref={result} className="flex scroll-mt-4 flex-wrap items-center justify-between gap-2 pt-2"><div><h2 className="text-[17px] font-semibold tracking-[-0.015em]">{run?"Historical":"Latest successful"} run #{s.id}</h2><p className="mt-1 text-sm text-soft">{time(s.started)}</p></div>
      {run&&<button type="button" className={button} onClick={()=>setRun(null)}>Back to latest</button>}</div>
      {quality.length>0&&<Notice tone="warn">Problems in this run: {quality.map(([name,v])=>`${name.replace(/_/g," ")} (${v})`).join(", ")}</Notice>}
      <Analytics snapshot={s}/></>}
    <Panel aria-labelledby="runs"><PanelHeader id="runs" title={`Run history (${data.total.toLocaleString()})`}/>
      <ul className="divide-y divide-line px-5 pb-2 text-sm">{data.items.map(i=><li key={i.id} className="flex min-h-14 items-center justify-between gap-4 py-3">
        <div className="min-w-0"><p className="flex flex-wrap items-center gap-2 font-medium">Run #{i.id}{i.error?<Tag tone="bad">Failed</Tag>:i.status!=="ok"&&<Tag>{first(i.status)}</Tag>}</p>
          <p className="mt-0.5 text-soft [overflow-wrap:anywhere]">{time(i.started)}. {i.error?i.error:(i.changed??0)+(i.changed===1?" change":" changes")}, took {i.elapsed_ms} ms</p></div>
        {i.status==="ok"&&<button type="button" className={buttons.small} aria-label={"View run "+i.id} onClick={()=>{setRun(i.id);result.current?.scrollIntoView({block:"start"});}}>View</button>}
      </li>)}</ul>
      {!data.items.length&&<p className="px-5 pb-5 text-sm text-soft">No run yet.</p>}
      {data.total>10&&<div className="flex items-center gap-3 border-t border-line px-5 py-3 text-sm text-soft"><button type="button" className={button} disabled={page===1} onClick={()=>setPage(page-1)}>Previous</button>Page {page}
        <button type="button" className={button} disabled={page*10>=data.total} onClick={()=>setPage(page+1)}>Next</button></div>}
    </Panel>
  </div>;
}
