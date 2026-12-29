import { useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ChevronLeft, ChevronRight, RefreshCw, Search } from "lucide-react";
import { api } from "../../lib/api";
import { button, failure, field, useAdmin, when, type Note } from "./adminRequests";
import { Ask, RequestState } from "./AdminData";
import { Facts, Notice, PageHeader, Panel, Tag } from "../../components/system";
import { Modal } from "../../components/system/Modal";
import { button as buttons, table } from "../../components/system/styles";

const small = buttons.small;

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

function Review({path, close, actions}: {path:string; close:()=>void; actions:ReactNode}) {
  const {data,error,reload} = useAdmin<Record<string,string|number|null>>(path);
  return <Modal title="Review details" size="lg" closeLabel="Close" onClose={close} footer={actions}>
    {!data ? <RequestState error={error} reload={reload}/> :
      <Facts className="lg:grid-cols-2" items={Object.entries(data).map(([key,value]) =>
        [<span key={key} className="inline-block first-letter:uppercase">{display(key)}</span>, <span key="value" className="whitespace-pre-wrap font-normal">{value || "Not provided"}</span>])}/>}
  </Modal>;
}

const toneOf = (state:string) => ["approved","active","accepted","completed","open","submitted"].includes(state) ? "good" : ["removed","rejected","inactive"].includes(state) ? "bad" : ["pending","review"].includes(state) ? "warn" : ["closed","cancelled","withdrawn"].includes(state) ? "neutral" : "info";
type Change = {label:string; row:Row; path:string; body?:object; danger:boolean};

/** `part` marks a list inside another page, which has the main heading. */
export default function Records({section, insights=false, part=false}: {section:Section; insights?:boolean; part?:boolean}) {
  const [title, first, group, metric, states, kinds] = pages[section];
  const [search,setSearch] = useState("");
  const [query] = useSearchParams();
  const [state,setState] = useState(() => part ? "" : (states as readonly string[]).find(s=>s===query.get("state")) ?? "");
  const [kind,setKind] = useState("");
  const [page,setPage] = useState(1);
  const [size,setSize] = useState(15);
  const [review,setReview] = useState<Row>();
  const [asking,setAsking] = useState<Change>();
  const [busy,setBusy] = useState(false);
  const [notice,setNotice] = useState<Note>();
  const subject = ["companies","jobs","applications"].includes(section) ? query.get("alert_subject") : null;
  const params = new URLSearchParams({search,state,kind,page:String(page),size:String(size)});
  if (subject) params.set("alert_subject",subject);
  const {data,error,reload} = useAdmin<Page>("records/"+section+"?"+params);
  const filtered = !!(search || state || kind);
  const clear = () => { reset(); setSearch(""); setState(""); setKind(""); };
  const reset = () => { setPage(1); setReview(undefined); setNotice(undefined); };
  async function change({row, path, body}:Change) {
    setAsking(undefined);
    setBusy(true);
    setNotice(undefined);
    try {
      await api.put("/admin/"+path,body);
      setNotice({tone:"good",text:"Saved changes for "+row.title+"."});
      setReview(undefined);
      if (state && data?.items.length===1 && page>1) setPage(page-1);
      reload();
    } catch(e) { setNotice(failure(e)); }
    finally { setBusy(false); }
  }
  function actions(r:Row, inside=false) {
    const edit = (label:string,path:string,body?:object,danger=false) =>
      <button type="button" className={inside ? danger ? buttons.dangerOutline : buttons.secondary : small} disabled={busy} onClick={()=>{setReview(undefined);setAsking({label,row:r,path,body,danger});}}>{label}</button>;
    const inspect = !inside && <button type="button" className={small} onClick={()=>setReview(r)}>Review</button>;
    if (section==="users" && r.kind!=="admin")
      return edit(r.state==="active"?"Deactivate":"Activate","users/"+r.id,{is_active:r.state!=="active"},r.state==="active");
    if (section==="companies") return <>{inspect}
      {r.state!=="approved" && edit("Verify & approve","companies/"+r.id+"/approval?approved=true")}
      {r.state!=="rejected" && edit(r.state==="approved"?"Revoke approval":"Reject","companies/"+r.id+"/approval?approved=false",undefined,true)}</>;
    if (section==="jobs") return <>{inspect}
      {r.state==="open" && edit("Remove listing","jobs/"+r.id+"/moderation?remove=true",undefined,true)}
      {r.state==="removed" && edit("Restore","jobs/"+r.id+"/moderation?remove=false")}</>;
    if (section==="alerts") return <Link className={small} to={"/admin/"+(r.state==="pending"?"companies":r.kind==="Posting volume"?"jobs":"applications")+"?alert_subject="+r.id}>Investigate</Link>;
    return null;
  }
  const hasActions = ["users","companies","jobs","alerts"].includes(section);
  const totalPages = Math.max(1,Math.ceil((data?.total || 0)/size));
  const name = insights ? "Candidate match insights" : title;
  const text = section==="alerts" ? "High volume is a signal for manual review. Set thresholds in Settings."
    : section==="jobs" ? "Removing a listing closes it to applicants and preserves hiring history."
    : section==="assessments" ? "Started attempts only. Company test grading remains private to the hiring company."
    : insights ? "Recorded job match scores. They describe how a resume fits the job text, not the chance of being hired." : undefined;
  const refresh = <button type="button" className={button} aria-label={"Refresh "+title} onClick={reload}><RefreshCw size={16} aria-hidden/></button>;
  const noMetric = insights || section==="applications" ? "Not scored" : section==="companies" ? "Not stated" : section==="alerts" ? "" : "None";
  return <section aria-label={name} className="space-y-4">
    {part ? <div className="flex items-end justify-between gap-3"><div><h2 className="text-[17px] font-semibold tracking-[-0.015em]">{name}</h2>{text && <p className="mt-1 text-sm text-soft">{text}</p>}</div>{refresh}</div>
      : <PageHeader title={name} text={text}>{refresh}</PageHeader>}
    {subject && <div className="flex flex-wrap items-center gap-3 text-sm">
      <span>{section==="applications"?"Candidate":"Company"} #{subject}{section!=="companies" && ", last 24 hours"}</span>
      <Link className={small} to={"/admin/"+section} onClick={()=>{reset();setSearch("");setState("");}}>Clear alert filter</Link>
    </div>}
    <div role="search" className="flex flex-wrap gap-3">
      <label className="relative min-w-0 grow basis-full sm:basis-64"><Search size={16} aria-hidden className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-faint"/>
        <input aria-label={"Search "+section} className={field+" w-full pl-9"} maxLength={120} value={search}
          placeholder="Search by name, ID or category" onChange={e=>{reset();setSearch(e.target.value);}}/></label>
      {states.length>0 && <select aria-label="Status" className={field+" max-sm:flex-1"} value={state} onChange={e=>{reset();setState(e.target.value);}}>
        <option value="">All statuses</option>{states.map(s=><option key={s} value={s}>{display(s)}</option>)}</select>}
      {kinds.length>0 && <select className={field+" max-sm:flex-1"} aria-label={group} value={kind} onChange={e=>{reset();setKind(e.target.value);}}>
        <option value="">All types</option>{kinds.map(s=><option key={s} value={s}>{display(s)}</option>)}</select>}
    </div>
    {notice && <Notice tone={notice.tone}>{notice.text}</Notice>}
    {review && <Review path={"review/"+section+"/"+review.id} close={()=>setReview(undefined)} actions={actions(review,true)}/>}
    {asking && <Ask title={asking.label+" "+asking.row.title+" (#"+asking.row.id+")?"} confirm={asking.label} danger={asking.danger} close={()=>setAsking(undefined)} run={()=>void change(asking)}/>}
    {!data ? <RequestState error={error} reload={reload}/> :
      <Panel className="overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className={table.head+" hidden md:table-header-group"}><tr>
              {[first,group,section==="audit"?"":"Status",metric,section==="interviews"?"Scheduled or created":"Date",hasActions?"Actions":""].filter(Boolean).map(x=>
                <th scope="col" className={table.th} key={x}>{x}</th>)}
            </tr></thead>
            <tbody>{data.items.map(r=>
              <tr key={r.id+"-"+r.kind} className={table.row+" grid grid-cols-[minmax(0,1fr)_auto] items-start gap-x-4 gap-y-1.5 px-5 py-4 md:table-row [&>td]:md:px-5 [&>td]:md:py-3.5"}>
                <td className="min-w-0 max-w-xs [overflow-wrap:anywhere]"><span className="font-medium first-letter:uppercase">{r.title}</span>
                  <span className="mt-0.5 block text-sm text-faint">{r.detail}</span></td>
                <td className="text-soft first-letter:uppercase max-md:order-1 max-md:col-span-2">{r.kind ? display(r.kind) : <span className="text-faint">Not stated</span>}</td>
                {section!=="audit" && <td><Tag tone={toneOf(r.state)}><span className="inline-block first-letter:uppercase">{display(r.state)}</span></Tag></td>}
                {metric && <td className={"text-soft tabular-nums max-md:order-1 max-md:col-span-2"+(r.metric===null && !noMetric?" max-md:hidden":"")}><span className="text-faint md:hidden">{metric.replace(" %","")}: </span>{r.metric === null ? <span className="text-faint">{noMetric}</span> : metric==="Match %" ? r.metric+"%" : r.metric}</td>}
                <td className="whitespace-nowrap text-soft tabular-nums max-md:order-1 max-md:col-span-2">{when(r.date)}</td>
                {hasActions && <td className="max-md:order-1 max-md:col-span-2 max-md:pt-1.5 max-md:empty:hidden"><div className="flex flex-wrap gap-2">{actions(r)}</div></td>}
              </tr>)}</tbody>
          </table>
        </div>
        {!data.items.length && <div className="space-y-3 p-10 text-center text-sm text-soft"><p>{filtered ? "No matching records" : "No records yet."}</p>{filtered && <button type="button" className={buttons.secondary} onClick={clear}>Clear filters</button>}</div>}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line px-5 py-3 text-sm text-soft tabular-nums">
          <span className="flex items-center gap-3">{data.total.toLocaleString()} {data.total===1?"record":"records"}
            <select aria-label="Rows per page" className={field} value={size} onChange={e=>{reset();setSize(Number(e.target.value));}}>{[15,30,60].map(n=><option key={n} value={n}>{n} rows</option>)}</select></span><div className="flex items-center gap-2">
            <button type="button" aria-label="Previous page" className={buttons.icon} disabled={page<=1} onClick={()=>{setReview(undefined);setPage(page-1);}}><ChevronLeft size={16} aria-hidden/></button>
            <span className="whitespace-nowrap">Page {page} of {totalPages}</span>
            <button type="button" aria-label="Next page" className={buttons.icon} disabled={page>=totalPages} onClick={()=>{setReview(undefined);setPage(page+1);}}><ChevronRight size={16} aria-hidden/></button>
          </div>
        </div>
      </Panel>}
  </section>;
}
