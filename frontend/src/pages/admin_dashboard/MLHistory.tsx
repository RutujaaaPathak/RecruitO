// RecruitO ranking incident history
import { useState } from "react";
import { RequestState } from "./AdminData";
import { button, useAdmin, when } from "./adminRequests";
import { Notice, Panel, PanelHeader, Tag } from "../../components/system";

type Reading = { type:string; source:string; model:string; metric:string;
  value?:number; limit?:number; scenario?:string; report?:string; previous?:number };
type Incident = {id:number; opened:string; observed:string; resolved:string|null;
  initial:Reading; latest:Reading; deliveries:Record<string,number>};
type History = {available:boolean; checked:string|null; healthy:boolean;
  enabled:boolean; total:number; items:Incident[]};
const reading=(a:Reading)=>[a.metric,a.value?.toFixed(3),a.scenario].filter(Boolean).join(" · ");

export default function MLHistory(){
  const [page,setPage]=useState(1);
  const {data,error,reload}=useAdmin<History>("ml-incidents?page="+page+"&size=10",60000);
  if(!data) return <RequestState error={error} reload={reload}/>;
  if(!data.available) return <Notice tone="warn">Incident history unavailable. Check database migration 0027.</Notice>;
  return <Panel aria-labelledby="incidents" className="pb-5 text-sm">
    <PanelHeader id="incidents" title={"Incident history ("+data.total.toLocaleString()+")"}><button type="button" className={button} onClick={reload}>Refresh history</button></PanelHeader>
    <p className="flex flex-wrap items-center gap-x-3 gap-y-2 px-5 pb-4 pt-1 text-soft"><Tag tone={data.healthy?"good":"warn"}>{data.healthy?"Monitor running":"Heartbeat overdue"}</Tag>
      {data.checked?"Last scan "+when(data.checked):"Waiting for first scan"}, email {data.enabled?"enabled":"disabled"}</p>
    {!data.items.length && <p className="px-5 text-soft">No recorded incidents on this page.</p>}
    <ul className="divide-y divide-line border-t border-line">{data.items.map(i=><li key={i.id}><details className="px-5 py-3.5">
      <summary className="rc-focus cursor-pointer rounded [overflow-wrap:anywhere]"><span className="ml-1 inline-flex flex-wrap items-center gap-2 align-middle"><Tag tone={i.resolved?"good":"warn"}>{i.resolved?"Resolved":"Open"}</Tag><b className="font-medium first-letter:uppercase">{i.latest.type}, {i.latest.model}</b><span className="text-faint">no. {i.id}, {i.latest.source} data, {when(i.opened)}</span>
        {!!i.deliveries.failed && <Tag tone="bad">Email delivery failed</Tag>}</span></summary>
      <dl className="mt-3 grid gap-x-6 gap-y-1.5 pl-4 sm:grid-cols-[10rem_1fr]">{([["Opening reading",reading(i.initial)],["Latest reading",reading(i.latest)],["Last observed",when(i.observed)],i.resolved && ["Resolved",when(i.resolved)],["Email events",Object.entries(i.deliveries).map(([state,n])=>n+" "+state).join(", ")||"None queued"]] as const).map(x=>x && <div key={x[0]} className="contents"><dt className="text-faint">{x[0]}</dt><dd>{x[1]}</dd></div>)}</dl>
    </details></li>)}</ul>
    {(page>1||data.total>10) && <div className="flex items-center gap-3 border-t border-line px-5 pt-4 text-soft">
      <button type="button" className={button} disabled={page<=1} onClick={()=>setPage(page-1)}>Previous</button>
      Page {page}
      <button type="button" className={button} disabled={page*10>=data.total} onClick={()=>setPage(page+1)}>Next</button>
    </div>}
  </Panel>;
}
