import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ChevronLeft, ChevronRight, RefreshCw, Search } from "lucide-react";
import { api } from "../../lib/api";
import { parseApiDate } from "../../lib/datetime";
import { button, field, message, panel, useAdmin } from "./adminRequests";
import { RequestState } from "./AdminData";

const pages = {
  users: ["User management", "Account", "Role", "", ["active","inactive"], ["user","company","admin"]],
  companies: ["Company reviews", "Company", "Industry", "Size", ["pending","approved","rejected"], []],
  jobs: ["Job listings", "Role", "Location", "Applicants", ["open","closed","removed"], []],
  applications: ["Applications", "Role", "Company", "Match %", ["applied","shortlisted","interviewed","accepted","rejected","withdrawn"], []],
  interviews: ["Hiring interviews", "Role", "Company", "Score", ["scheduled","completed","cancelled"], []],
  assessments: ["Assessment activity", "Participant", "Test", "Result", ["in_progress","completed","submitted"], ["aptitude","technical","Coding","Job MCQ","hr mock","technical mock","hr video","technical video","Company test"]],
  alerts: ["Platform alerts", "Subject", "Signal", "Count", ["pending","review"], []],
  audit: ["Admin activity", "Action", "Target", "Target ID", [], ["account","company","job","report","profile","settings","job edit"]],
} as const;

type Section = keyof typeof pages;
type Row = {id:number; title:string; detail:string|null; kind:string|null; state:string; metric:string|null; date:string};
type Page = {total:number; items:Row[]};
const display = (s: string) => s === "user" ? "candidate" : s.replace(/_/g," ").replace(/^hr /,"HR ");

function Review({path, close}: {path:string; close:()=>void}) {
  const {data,error,reload} = useAdmin<Record<string,string|number|null>>(path);
  return <section className={panel + " border-violet-400/50"}>
    <div className="flex justify-between items-center mb-3"><h3 className="font-semibold">Review details</h3>
      <button className={button} onClick={close}>Close</button></div>
    {!data ? <RequestState error={error} reload={reload}/> :
      <dl className="grid md:grid-cols-2 gap-3">{Object.entries(data).map(([key,value]) =>
        <div key={key} className="min-w-0"><dt className="capitalize text-slate-400 text-xs">{display(key)}</dt>
          <dd className="whitespace-pre-wrap break-words text-sm">{value || "Not provided"}</dd></div>)}</dl>}
  </section>;
}

export default function Records({section, insights=false}: {section:Section; insights?:boolean}) {
  const [title, first, group, metric, states, kinds] = pages[section];
  const [search,setSearch] = useState("");
  const [state,setState] = useState("");
  const [kind,setKind] = useState("");
  const [page,setPage] = useState(1);
  const [size,setSize] = useState(15);
  const [review,setReview] = useState("");
  const [busy,setBusy] = useState(false);
  const [notice,setNotice] = useState("");
  const [query] = useSearchParams();
  const subject = ["companies","jobs","applications"].includes(section) ? query.get("alert_subject") : null;
  const params = new URLSearchParams({search,state,kind,page:String(page),size:String(size)});
  if (subject) params.set("alert_subject",subject);
  const {data,error,reload} = useAdmin<Page>("records/"+section+"?"+params);
  const reset = () => { setPage(1); setReview(""); setNotice(""); };
  async function change(label:string, row:Row, path:string, body?:object) {
    if (!window.confirm(label+" "+row.title+" (#"+row.id+")?")) return;
    setBusy(true);
    setNotice("");
    try {
      await api.put("/admin/"+path,body);
      setNotice("Saved changes for "+row.title+".");
      setReview("");
      if (state && data?.items.length===1 && page>1) setPage(page-1);
      reload();
    } catch(e) { setNotice(message(e)); }
    finally { setBusy(false); }
  }
  function actions(r:Row) {
    const edit = (label:string,path:string,body?:object) =>
      <button className={button} disabled={busy} onClick={()=>void change(label,r,path,body)}>{label}</button>;
    const inspect = <button className={button} onClick={()=>setReview("review/"+section+"/"+r.id)}>Review</button>;
    if (section==="users" && r.kind!=="admin")
      return edit(r.state==="active"?"Deactivate":"Activate","users/"+r.id,{is_active:r.state!=="active"});
    if (section==="companies") return <>{inspect}
      {r.state!=="approved" && edit("Verify & approve","companies/"+r.id+"/approval?approved=true")}
      {r.state!=="rejected" && edit(r.state==="approved"?"Revoke approval":"Reject","companies/"+r.id+"/approval?approved=false")}</>;
    if (section==="jobs") return <>{inspect}
      {r.state==="open" && edit("Remove listing","jobs/"+r.id+"/moderation?remove=true")}
      {r.state==="removed" && edit("Restore","jobs/"+r.id+"/moderation?remove=false")}</>;
    if (section==="alerts") return <Link className={button} to={"/admin/"+(r.state==="pending"?"companies":r.kind==="Posting volume"?"jobs":"applications")+"?alert_subject="+r.id}>Investigate</Link>;
    return null;
  }
  const hasActions = ["users","companies","jobs","alerts"].includes(section);
  const totalPages = Math.max(1,Math.ceil((data?.total || 0)/size));
  return <section className="space-y-4">
    <div className="flex items-center justify-between gap-3">
      <h2 className="text-2xl font-semibold">{insights?"Candidate match insights":title}</h2>
      <button className={button} aria-label={"Refresh "+title} onClick={reload}><RefreshCw size={16}/></button>
    </div>
    {subject && <div className="flex flex-wrap items-center gap-3 text-sm text-violet-200">
      <span>{section==="applications"?"Candidate":"Company"} #{subject}{section!=="companies" && " - last 24 hours"}</span>
      <Link className={button} to={"/admin/"+section} onClick={()=>{reset();setSearch("");setState("");}}>Clear alert filter</Link>
    </div>}
    {section==="alerts" && <p className="text-slate-400 text-sm">High volume is a signal for manual review. Set thresholds in Settings.</p>}
    {section==="jobs" && <p className="text-slate-400 text-sm">Removing a listing closes it to applicants and preserves hiring history.</p>}
    {section==="assessments" && <p className="text-slate-400 text-sm">Started attempts only. Company test grading remains private to the hiring company.</p>}
    {insights && <p className="text-slate-400 text-sm">Recorded job match scores. A dash means no score is available.</p>}
    <div className="flex flex-wrap gap-2">
      <label className="relative flex-1 min-w-[12rem]"><Search size={16} className="absolute left-3 top-3.5 text-slate-400"/>
        <input aria-label={"Search "+section} className={field+" w-full pl-9"} maxLength={120} value={search}
          placeholder="Search by name, ID or category" onChange={e=>{reset();setSearch(e.target.value);}}/></label>
      {states.length>0 && <select aria-label="Status" className={field} value={state} onChange={e=>{reset();setState(e.target.value);}}>
        <option value="">All statuses</option>{states.map(s=><option key={s} value={s}>{display(s)}</option>)}</select>}
      {kinds.length>0 && <select className={field} aria-label={group} value={kind} onChange={e=>{reset();setKind(e.target.value);}}>
        <option value="">All types</option>{kinds.map(s=><option key={s} value={s}>{display(s)}</option>)}</select>}
      <select aria-label="Rows per page" className={field} value={size} onChange={e=>{reset();setSize(Number(e.target.value));}}>
        {[15,30,60].map(n=><option key={n} value={n}>{n} rows</option>)}</select>
    </div>
    {notice && <p role="status" className="text-violet-200">{notice}</p>}
    {review && <Review path={review} close={()=>setReview("")}/>}
    {!data ? <RequestState error={error} reload={reload}/> :
      <div className="rounded-2xl bg-slate-900 border border-white/10 overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="hidden md:table-header-group bg-white/5 text-slate-400"><tr>
              {[first,group,"Status",metric,section==="interviews"?"Schedule / created":"Date",hasActions?"Actions":""].filter(Boolean).map(x=>
                <th className="px-4 py-3 font-medium" key={x}>{x}</th>)}
            </tr></thead>
            <tbody className="divide-y divide-white/10">{data.items.map(r=>
              <tr key={r.id+"-"+r.kind} className="grid gap-2 p-4 md:table-row hover:bg-white/[.025] [&>td]:md:p-4">
                <td className="break-words max-w-xs"><strong className="font-medium">{r.title}</strong>
                  <div className="text-xs text-slate-400 mt-1">{r.detail}</div></td>
                <td className="capitalize">{r.kind ? display(r.kind) : "-"}</td>
                <td><span className={"inline-flex capitalize text-xs px-2 py-1 rounded-lg "+(
                  ["approved","active","accepted","completed","open","submitted"].includes(r.state)?"bg-teal-400/10 text-teal-200":
                  ["removed","rejected","inactive"].includes(r.state)?"bg-rose-400/10 text-rose-200":"bg-blue-400/10 text-blue-200")}>{display(r.state)}</span></td>
                {metric && <td><span className="md:hidden text-slate-400">{metric} </span>{r.metric ?? "-"}</td>}
                <td className="text-xs text-slate-400">{parseApiDate(r.date)?.toLocaleString()}</td>
                {hasActions && <td><div className="flex flex-wrap gap-2">{actions(r)}</div></td>}
              </tr>)}</tbody>
          </table>
        </div>
        {!data.items.length && <p className="p-8 text-center text-slate-400">No matching records</p>}
        <div className="flex flex-wrap justify-between items-center gap-2 border-t border-white/10 px-4 py-3 text-sm text-slate-400">
          <span>{data.total} {data.total===1?"record":"records"}</span><div className="flex items-center gap-2">
            <button aria-label="Previous page" className={button} disabled={page<=1} onClick={()=>{setReview("");setPage(page-1);}}><ChevronLeft size={16}/></button>
            {page} / {totalPages}
            <button aria-label="Next page" className={button} disabled={page>=totalPages} onClick={()=>{setReview("");setPage(page+1);}}><ChevronRight size={16}/></button>
          </div>
        </div>
      </div>}
  </section>;
}
