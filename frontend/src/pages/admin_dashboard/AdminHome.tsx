import { useState } from "react";
import { Link } from "react-router-dom";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Download } from "lucide-react";
import { api } from "../../lib/api";
import { parseApiDate } from "../../lib/datetime";
import { button, field, message, panel, useAdmin } from "./adminRequests";
import { RequestState } from "./AdminData";

const trends = [
  ["users","New non-admin accounts","#a78bfa"], ["jobs","Jobs posted","#38bdf8"],
  ["applications","Applications","#34d399"], ["assessments","Assessment attempts","#fbbf24"],
  ["accepted","Accepted applications","#f472b6"]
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
  ["candidates","Candidates","users"],["total_companies","Companies","companies"],
  ["total_jobs","Job listings","jobs"],["total_applications","Applications","applications"],
  ["company_tests","Company assessments","assessments"],["attempts","Assessment attempts","assessments"],
  ["active","Active accounts","users"],["pending","Pending approvals","notifications"]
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

export default function AdminHome({reports=false}:{reports?:boolean}) {
  const [days,setDays] = useState("");
  const [saving,setSaving] = useState(false);
  const [warning,setWarning] = useState("");
  const {data,error,reload} = useAdmin<Metrics>("analytics"+(days?"?days="+days:""));
  async function download(period:number) {
    setSaving(true);
    setWarning("");
    try { csv(await api.post<Metrics>("/admin/reports?days="+period)); }
    catch(e) { setWarning(message(e)); }
    finally { setSaving(false); }
  }
  if (!data) return <RequestState error={error} reload={reload}/>;
  return <div className="space-y-6">
    <div className="flex flex-wrap gap-3 items-center justify-between">
      <h1 className="text-2xl md:text-3xl font-semibold">{reports?"Analytics & reports":"Platform overview"}</h1>
      <div className="flex flex-wrap gap-2">
        <select className={field} aria-label="Reporting window" value={data.days} onChange={e=>setDays(e.target.value)}>
          {[7,30,90].map(n=><option value={n} key={n}>Last {n} days</option>)}
        </select>
        <button className={button+" flex gap-2 items-center"} disabled={saving} onClick={()=>void download(data.days)}>
          <Download size={16}/>{saving?"Preparing...":"Download CSV"}
        </button>
      </div>
    </div>
    {warning && <p role="alert">{warning}</p>}
    <section className="grid grid-cols-2 xl:grid-cols-4 gap-3">
      {cards.map(([key,name,url])=><Link key={key} to={"/admin/"+url} className={panel+" hover:border-violet-400/60"}>
        <div className="text-sm text-slate-300">{name}</div>
        <div className="text-3xl font-semibold mt-3 tabular-nums">{data[key].toLocaleString()}</div>
        {key==="total_jobs" && <div className="text-sky-300 text-xs mt-1">{data.open_jobs} open</div>}
        {key==="active" && <div className="text-teal-300 text-xs mt-1">Enabled out of {data.total_users}</div>}
      </Link>)}
    </section>
    <p className="text-sm text-slate-400">Current totals include {data.total_interviews} hiring interviews and {data.total_resumes} resumes. The date range applies to daily activity below.</p>
    <div className="grid gap-4 xl:grid-cols-2">
      <section className={panel}>
        <h2 className="font-semibold mb-4">Current application outcomes</h2>
        {Object.entries(data.funnel).map(([name,count])=><div key={name} className="my-3">
          <div className="flex justify-between text-sm capitalize mb-1"><span>{name}</span><span>{count}</span></div>
          <div className="rounded-full bg-white/10 h-2"><div className="bg-violet-400 h-full rounded-full" style={{width:100*count/Math.max(1,data.total_applications)+"%"}}/></div>
        </div>)}
        {!data.total_applications && <p>No applications yet.</p>}
      </section>
      <section className={panel}>
        <h2 className="font-semibold mb-3">Recent platform activity</h2>
        {data.recent.map((item,i)=><div key={i} className="flex justify-between gap-2 text-sm py-1.5 border-b border-white/5">
          <span>{events[item.event]}</span><time className="text-slate-400">{parseApiDate(item.date)?.toLocaleString()}</time></div>)}
        {!data.recent.length && <p>No activity yet.</p>}
      </section>
    </div>
    <section>
      <h2 className="text-xl font-semibold">Daily activity</h2>
      <p className="text-sm text-slate-400 mt-1 mb-4">UTC dates. Accepted counts reflect current outcomes grouped by application date. Exports include aggregate data only.</p>
      <div className="grid gap-4 xl:grid-cols-2">
        {trends.map(([key,name,color])=><article className={panel+" min-w-0"} key={key}>
          <h3 className="flex justify-between font-medium mb-3">{name}<span style={{color}}>{data.daily.reduce((sum,d)=>sum+d[key],0)}</span></h3>
          <ResponsiveContainer width="100%" height={175}>
            <AreaChart data={data.daily} margin={{top:8,right:14,left:-26,bottom:0}}>
              <CartesianGrid vertical={false} stroke="#243149"/>
              <XAxis dataKey="date" tickFormatter={v=>String(v).slice(5)} minTickGap={24} fontSize={11} stroke="#94a3b8"/>
              <YAxis allowDecimals={false} fontSize={11} stroke="#94a3b8"/>
              <Tooltip contentStyle={{background:"#0f172a",border:"1px solid #334155",borderRadius:12}}/>
              <Area type="linear" name={name} dataKey={key} stroke={color} fill={color} fillOpacity={0.12} strokeWidth={2} isAnimationActive={false}/>
            </AreaChart>
          </ResponsiveContainer>
        </article>)}
      </div>
    </section>
  </div>;
}
