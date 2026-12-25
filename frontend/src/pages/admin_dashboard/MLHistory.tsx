// RecruitO ranking incident history
import { useState } from "react";
import { RequestState } from "./AdminData";
import { button, panel, useAdmin } from "./adminRequests";

type Reading = { type:string; source:string; model:string; metric:string;
  value?:number; limit?:number; scenario?:string; report?:string; previous?:number };
type Incident = {id:number; opened:string; observed:string; resolved:string|null;
  initial:Reading; latest:Reading; deliveries:Record<string,number>};
type History = {available:boolean; checked:string|null; healthy:boolean;
  enabled:boolean; total:number; items:Incident[]};
const when=(value:string)=>new Date(value).toLocaleString();
const reading=(a:Reading)=>[a.metric,a.value?.toFixed(3),a.scenario].filter(Boolean).join(" · ");

export default function MLHistory(){
  const [page,setPage]=useState(1);
  const {data,error,reload}=useAdmin<History>("ml-incidents?page="+page+"&size=10",60000);
  if(!data) return <RequestState error={error} reload={reload}/>;
  if(!data.available) return <p className={panel}>Incident history unavailable. Check database migration 0027.</p>;
  return <section className={panel+" space-y-3 text-sm"}>
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h2 className="text-lg font-semibold">Incident history · {data.total}</h2>
      <button className={button} onClick={reload}>Refresh history</button>
    </div>
    <div className="flex flex-wrap gap-3">
      <span className={data.healthy?"text-emerald-300":"text-amber-300"}>{data.healthy?"Monitor running":"Heartbeat overdue"}</span>
      <span>{data.checked?"Last successful scan · "+when(data.checked):"Waiting for first scan"}</span>
      <span className="text-slate-300">Email {data.enabled?"enabled":"disabled"}</span>
    </div>
    {!data.items.length && <p className="text-slate-400">No recorded incidents on this page.</p>}
    {data.items.map(i=><details key={i.id} className="rounded-xl bg-slate-950/60 p-3">
      <summary className="cursor-pointer break-words">
        <span className={i.resolved?"text-emerald-300":"text-amber-300"}>{i.resolved?"Resolved":"Open"}</span>
        {" · #"+i.id+" · "+i.latest.source+" · "+i.latest.model+" · "+i.latest.type+" · "+when(i.opened)}
        {!!i.deliveries.failed && <strong className="text-rose-300"> · Email delivery failed</strong>}
      </summary>
      <div className="mt-3 space-y-1 text-slate-300">
        <p>Opening reading · {reading(i.initial)}</p>
        <p>Latest reading · {reading(i.latest)}</p>
        <p>Last observed · {when(i.observed)}</p>
        {i.resolved && <p>Resolved · {when(i.resolved)}</p>}
        <p>Email events · {Object.entries(i.deliveries).map(([state,n])=>n+" "+state).join(", ")||"None queued"}</p>
      </div>
    </details>)}
    {(page>1||data.total>10) && <div className="flex items-center gap-3">
      <button className={button} disabled={page<=1} onClick={()=>setPage(page-1)}>Previous</button>
      Page {page}
      <button className={button} disabled={page*10>=data.total} onClick={()=>setPage(page+1)}>Next</button>
    </div>}
  </section>;
}
