import { useState } from "react";
import { Link } from "react-router-dom";
import { CircleCheck, Clock, Download } from "lucide-react";
import { api } from "../../lib/api";
import { button, failure, field, useAdmin, when, type Note } from "./adminRequests";
import { Notice, PageHeader, Panel, PanelHeader, Tabs, TextLink } from "../../components/system";
import Landscape, { Foot, greeting } from "../../components/landscape";
import { Bars, Columns } from "../../components/system/charts";
import { cn } from "@/lib/utils";
import { useMonitoring } from "./MLSignals";
import { RequestState } from "./AdminData";

const trends = [
  ["users","New non-admin accounts"], ["jobs","Jobs posted"],
  ["applications","Applications"], ["assessments","Assessment attempts"],
  ["accepted","Accepted applications"]
] as const;
type Series = typeof trends[number][0];
type Metrics = {
  candidates:number; active:number; total_companies:number; total_jobs:number; total_applications:number;
  total_users:number; total_interviews:number; total_resumes:number; open_jobs:number;
  attempts:number; company_tests:number; pending:number; days:number;
  recent: {event:Series; date:string}[];
  daily: (Record<Series,number> & {date:string})[];
  funnel: Record<string,number>;
};
const cards = [
  ["candidates","Candidates"],["total_companies","Companies"],
  ["total_jobs","Job listings"],["total_applications","Applications"],
  ["company_tests","Company assessments"],["attempts","Assessment attempts"],
  ["active","Active accounts"],["pending","Pending approvals"]
] as const;
const events = {users:"Account registered",jobs:"Job posted",applications:"Application received",assessments:"Assessment started",accepted:"Application accepted"};

function csv(data:Metrics) {
  const rows = [
    ["Daily activity (UTC)", ...trends.map(t=>t[1]+" by creation or start date")],
    ...data.daily.map(d=>[d.date,...trends.map(t=>d[t[0]])]), [],
    ["Platform totals","Count"], ...cards.map(([key,name])=>[name,data[key]]),
    ["Open listings",data.open_jobs],["Interviews",data.total_interviews],["Resumes",data.total_resumes],
    ["Total accounts",data.total_users],[],["Current application status","Count"],...Object.entries(data.funnel)
  ];
  const url = URL.createObjectURL(new Blob([rows.map(r=>r.join(",")).join("\r\n")],{type:"text/csv;charset=utf-8"}));
  const link = document.createElement("a");
  link.href=url;
  link.download="RecruitO-"+data.daily[0].date+"-to-"+data.daily[data.daily.length-1].date+".csv";
  link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}

/** What only an administrator can settle, each with the page where it is done. */
function Attention({pending}:{pending:number}) {
  const signals = useMonitoring(), health = useAdmin<{unresolved_official?:number}>("execution/overview");
  const alerts = signals.data?.signals.alerts.length, stuck = health.data?.unresolved_official;
  const items = ([
    [pending, pending===1?"company waits for approval":"companies wait for approval", "/admin/companies?state=pending"],
    [stuck??0, stuck===1?"assessment answer could not be graded":"assessment answers could not be graded", "/admin/system-health"],
    [alerts??0, alerts===1?"candidate ranking alert":"candidate ranking alerts", "/admin/ml-monitoring"],
  ] as const).filter(([n])=>n>0);
  const unknown = [health.error && "code grading", signals.error && "ranking alerts"].filter(Boolean).join(" and ");
  const checking = !health.data && !health.error || !signals.data && !signals.error;
  return <Panel aria-labelledby="attention"><PanelHeader id="attention" title="Needs attention"/>
    <div className="px-5 pb-4 pt-1 text-sm">
      {items.length>0 && <ul className="divide-y divide-line">{items.map(([n,text,path])=><li key={path} className="flex items-center gap-3 py-2.5"><Clock size={16} aria-hidden className="shrink-0 text-warn"/><span className="min-w-0 flex-1"><b className="font-semibold tabular-nums">{n.toLocaleString()}</b> {text}</span><TextLink to={path} aria-label={`Open: ${text}`}>Open</TextLink></li>)}</ul>}
      {checking ? <p className="py-2 text-soft">Checking...</p> : unknown ? <p className="py-2 text-warn">Could not check {unknown}.</p> : !items.length && <p className="flex items-center gap-2 py-2 text-soft"><CircleCheck size={16} aria-hidden className="text-good"/>Nothing is waiting for you.</p>}
    </div></Panel>;
}

export default function AdminHome({reports=false}:{reports?:boolean}) {
  const [days,setDays] = useState("");
  const [saving,setSaving] = useState(false);
  const [warning,setWarning] = useState<Note>();
  const [shown,setShown] = useState<string>("applications");
  const {data,error,reload} = useAdmin<Metrics>("analytics"+(days?"?days="+days:""));
  async function download(period:number) {
    setSaving(true);
    setWarning(undefined);
    try { csv(await api.post<Metrics>("/admin/reports?days="+period)); }
    catch(e) { setWarning(failure(e)); }
    finally { setSaving(false); }
  }
  if (!data) return <RequestState error={error} reload={reload}/>;
  const utc = (day:string, year?:"numeric") => new Date(day+"T00:00:00Z").toLocaleDateString(undefined,{day:"numeric",month:"short",year,timeZone:"UTC"});
  const controls = <>
      <select className={field} aria-label="Reporting window" value={data.days} onChange={e=>setDays(e.target.value)}>
        {[7,30,90].map(n=><option value={n} key={n}>Last {n} days</option>)}
      </select>
      <button type="button" className={button} disabled={saving} onClick={()=>void download(data.days)}>
        <Download size={16} aria-hidden/>{saving?"Preparing...":"Download CSV"}
      </button>
  </>;
  const n = (value:number, one:string, many=one+"s") => value.toLocaleString()+" "+(value===1?one:many);
  const totals: [string,number,string,string][] = [
    ["Candidates",data.candidates,n(data.total_resumes,"resume"),"users"],
    ["Companies",data.total_companies,data.pending ? n(data.pending,"waits for approval","wait for approval") : "None waiting for approval","companies"],
    ["Job listings",data.total_jobs,n(data.open_jobs,"open","open"),"jobs"],
    ["Applications",data.total_applications,n(data.total_interviews,"hiring interview"),"applications"],
    ["Assessment attempts",data.attempts,n(data.company_tests,"company test"),"assessments"],
    ["Active accounts",data.active,"Out of "+data.total_users.toLocaleString(),"users"],
  ];
  const closed = ["rejected","withdrawn"].filter(s=>data.funnel[s]).map(s=>`${data.funnel[s].toLocaleString()} ${s}`).join(", ");
  const body = <>
    {warning && <Notice tone={warning.tone}>{warning.text}</Notice>}
    <section aria-label="Platform totals" className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-line bg-line shadow-panel lg:grid-cols-3">
      {totals.map(([name,value,note,url])=><Link key={name} to={"/admin/"+url} className="rc-focus block bg-surface p-4 transition-colors -outline-offset-2 hover:bg-sunken/60 sm:p-5">
        <span className="block text-sm text-soft">{name}{" "}</span>
        <span className="mt-2 block text-[28px] font-semibold leading-none tracking-[-0.03em] tabular-nums">{value.toLocaleString()}{" "}</span>
        <span className="mt-2 block text-sm text-faint">{note}</span>
      </Link>)}
    </section>
    <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 xl:grid-cols-2">
      <div className={cn("xl:space-y-6",!reports && "max-xl:contents")}>
        {!reports && <div className="max-xl:order-first"><Attention pending={data.pending}/></div>}
        <Panel aria-labelledby="outcomes">
          <PanelHeader id="outcomes" title="Current application outcomes"/>
          <div className="px-5 pb-5 pt-2">{data.total_applications
            ? <Bars rows={Object.entries(data.funnel).map(([name,value])=>({name:name[0].toUpperCase()+name.slice(1),value}))}/>
            : <p className="text-sm text-soft">No applications yet.</p>}</div>
        </Panel>
      </div>
      <Panel aria-labelledby="recent">
        <PanelHeader id="recent" title="Recent platform activity"/>
        <ul className="divide-y divide-line px-5 pb-3 pt-1 text-sm">{data.recent.map((item,i)=><li key={i} className="flex flex-wrap justify-between gap-x-3 py-3">
          <span>{events[item.event]}</span><time className="text-faint tabular-nums">{when(item.date)}</time></li>)}</ul>
        {!data.recent.length && <p className="px-5 pb-5 text-sm text-soft">No activity yet.</p>}
      </Panel>
    </div>
    <section aria-labelledby="daily" className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3"><div><h2 id="daily" className="text-[17px] font-semibold tracking-[-0.015em]">Daily activity, last {data.days} days</h2>
        <p className="mt-1 max-w-[80ch] text-sm text-soft">Days follow UTC. Accepted applications are counted on the day the candidate applied.{reports && " The CSV file holds totals only, no names."}</p></div>
        {!reports && <TextLink to="/admin/reports">All charts</TextLink>}</div>
      {!reports && <Tabs label="Daily activity" items={trends} active={shown} go={setShown}/>}
      <div className={cn("grid grid-cols-[minmax(0,1fr)] gap-6",reports && "xl:grid-cols-2")}>
        {trends.filter(([key])=>reports || key===shown).map(([key,name])=><Panel key={key} aria-label={name} className={cn("p-5",reports && "xl:last:col-span-2")}>
          <h3 className="mb-5 flex items-baseline justify-between gap-3 text-[15px] font-semibold tracking-normal">{name}{" "}<span className="tabular-nums">{data.daily.reduce((sum,d)=>sum+d[key],0).toLocaleString()}</span></h3>
          <Columns caption={name+" per day"} every={Math.ceil(data.daily.length/4)} unit={n=>`${n.toLocaleString()} on this day`}
            points={data.daily.map(d=>({label:utc(d.date),full:utc(d.date,"numeric"),value:d[key]}))}/>
        </Panel>)}
      </div>
    </section>
  </>;
  if (reports) return <div className="space-y-6"><PageHeader title="Analytics & reports" text="Counts across all accounts, companies and jobs.">{controls}</PageHeader>{body}</div>;
  return <div>
    <Landscape what="All applications" limit={1280} title={greeting()} text="Every application on RecruitO, on its way to an offer." closed={closed} actions={controls}
      camps={["applied","shortlisted","interviewed","accepted"].map(s=>({name:s[0].toUpperCase()+s.slice(1),count:data.funnel[s]??0,path:"/admin/applications"}))}/>
    <Foot wide>{body}</Foot>
  </div>;
}
