import {useEffect,useRef,useState} from "react";
import {BackButton} from "../../../components/system";
import {ActionState,Badge,Button,Check,Confirm,Empty,JobPick,LoadState,Page,Pager,Pick,State,Tabs,Text,day,hget,inset,muted,newKey,nice,panel,plural,post,primary,put,toUtc,useAccess,useAction,useAssessments,useJobList,useLoad,useReviewers,useView,when,type JobRef,type Named} from "./shared";
import {Rubrics,Workflows,type StageView} from "./Workflows";
import {FeedbackView,type Feedback} from "./Feedback";
import {MeetingCard,type Meeting} from "./Rounds";

type Row={id:number;application:number;candidate:Named;state:string;stage:number;stage_name:string;kind:string;version:number;entered:string;due:string|null;late:boolean;revision:number;applied:string;match:number|null;reviewers:(Named&{done:boolean})[];assessment:{status:string;percentage:number|null}|null;feedback:{open:number;total:number}|null;interview:{status:string;at:string|null;round:number;response:string|null}|null;offer:string|null;actions:string[]};
type Board={job:number;version:number|null;versions:{id:number;number:number;current:boolean;stages:(StageView&{counts:Record<string,number>})[]}[];total:number;page:number;size:number;outside:number;rows:Row[]};
type Test={id:number;stage:number;attempt:number;status:string;progress:string|null;title:string;percentage:number|null;opens:string|null;closes:string|null;finished:string|null;note:string;reviewed_by:string|null};
type Detail={application:number;candidate:Named;job:JobRef;status:string;applied:string;contact:{email:string;phone:string|null}|null;workflow:{id:number;state:string;stage:number;revision:number;entered:string;due:string|null;stages:StageView[];blockers:string[];actions:string[]}|null;
  history:{id:number;action:string;source:string|null;target:string|null;reason:string;by:string;at:string}[];tests:Test[];interviews:Meeting[];feedback:Feedback|null;reviews:{id:number;stage:number;reviewer:Named;status:string;note:string;due:string|null}[];notes:{id:number;body:string;shared:boolean;by:string;at:string}[];offer:{id:number;status:string}|null};

const names:Record<string,string>={advance:"Move to next stage",return:"Return to a stage",hold:"Put on hold",resume:"Resume",skip:"Skip stage",select:"Select candidate",reject:"Reject",reopen:"Reopen"};
const views=[["board","Board"],["table","Table"],["workflows","Workflows"],["rubrics","Scorecard templates"]] as const;

export default function Pipeline() {
  const {view,params,go}=useView(views.map(v=>v[0])),application=Number(params.get("application"))||0,job=Number(params.get("job"))||0,jobs=useJobList(),{can}=useAccess();
  // Without a choice, the vacancy with the most applicants opens. An empty board says little.
  const chosen=job||(jobs.data?.length?jobs.data.reduce((a,b)=>b.applicants>a.applicants?b:a).id:0);
  const tabs=views.filter(([k])=>k!=="rubrics"||can("scorecards")||can("applications"));
  return <Page title="Recruitment Pipelines" need={["applications","view"]} note="Every move is checked and recorded. RecruitO never selects or rejects anyone by itself.">
    {application?<Application key={application} id={application} back={()=>go({application:null})}/>:<><Tabs items={tabs} view={view} go={v=>go({view:v})}/>
      {view==="workflows"?<Workflows/>:view==="rubrics"?<Rubrics/>:!can("applications")?<Empty>Your role can see workflows, but not applications.</Empty>:<>
        <div className="max-w-md"><JobPick jobs={jobs.data} value={chosen||""} change={j=>go({job:j||null})}/><LoadState error={jobs.error} loading={false} retry={()=>void jobs.reload()}/></div>
        {jobs.data&&(jobs.data.length?<BoardView key={chosen} job={chosen} table={view==="table"} open={id=>go({application:id})} flows={()=>go({view:"workflows"})}/>:<Empty>Post a vacancy to start a pipeline.</Empty>)}</>}</>}
  </Page>;
}

const blank={text:"",stage:"",state:"",reviewer:"",late:false,sort:"entered"};
function BoardView({job,table,open,flows}:{job:number;table:boolean;open:(id:number)=>void;flows:()=>void}) {
  const [f,setF]=useState(blank),[text,setText]=useState(""),[page,setPage]=useState(1),[picked,setPicked]=useState<number[]>([]),people=useReviewers(),a=useAction(),{can}=useAccess();
  const q=new URLSearchParams({page:String(page),size:table?"25":"100",sort:f.sort,...(f.text&&{text:f.text}),...(f.stage&&{stage:f.stage}),...(f.state&&{state:f.state}),...(f.reviewer&&{reviewer:f.reviewer}),...(f.late&&{late:"true"})}).toString();
  const {data,error,busy,reload}=useLoad(()=>hget<Board>(`/pipeline/${job}?${q}`),`b${job}${q}`);
  const set=(k:keyof typeof blank,v:string|boolean)=>{setF({...f,[k]:v});setPage(1)};
  const more=[f.stage,f.state,f.reviewer,f.late,f.sort!==blank.sort].filter(Boolean).length;
  const stages=data?.versions.flatMap(v=>v.stages.map(s=>({...s,title:v.current?s.name:`${s.name} (version ${v.number})`})))??[];
  const toggle=(id:number)=>setPicked(p=>p.includes(id)?p.filter(x=>x!==id):[...p,id]);
  return <div className="space-y-4">
    {(!data||data.version!==null)&&<form className="space-y-3" onSubmit={e=>{e.preventDefault();set("text",text)}}><div className="flex flex-wrap items-end gap-3"><Text label="Candidate name" value={text} change={setText} maxLength={80}/><Button variant="outline">Find</Button></div>
      <details open={more>0||undefined}><summary className="rc-focus w-fit cursor-pointer rounded text-sm font-medium text-brand-ink">Filters and order{more?` (${more} on)`:""}</summary><div className="mt-3 grid items-end gap-3 sm:grid-cols-2 lg:grid-cols-5">
      <Pick label="Stage" value={f.stage} change={v=>set("stage",v)}><option value="">All stages</option>{stages.map(s=><option key={s.id} value={s.id}>{s.title}</option>)}</Pick>
      <Pick label="State" value={f.state} change={v=>set("state",v)}><option value="">All states</option>{["active","on_hold","selected","rejected","withdrawn","completed"].map(s=><option key={s} value={s}>{nice(s)}</option>)}</Pick>
      <Pick label="Reviewer" value={f.reviewer} change={v=>set("reviewer",v)}><option value="">Anyone</option>{people.data?.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</Pick>
      <Pick label="Order" value={f.sort} change={v=>set("sort",v)}><option value="entered">Longest in stage</option><option value="due">Deadline</option><option value="name">Name</option><option value="applied">Newest application</option></Pick>
      <div className="pb-2.5"><Check label="Overdue only" value={f.late} change={v=>set("late",v)}/></div></div></details></form>}
    <LoadState error={error} loading={!data&&busy&&"Loading pipeline"} retry={()=>void reload()}/><ActionState {...a}/>
    {data&&!data.version&&<Empty>This vacancy has no workflow yet. <button className="font-medium text-brand-ink underline-offset-4 hover:underline" onClick={flows}>Choose or create one</button>.</Empty>}
    {data&&data.version&&data.outside>0&&can("move")&&<div className={panel+" flex flex-wrap items-center gap-3 text-sm"}>{plural(data.outside,"earlier application")} not in this workflow yet.<Confirm ask={`Start ${data.outside} at the first stage?`} disabled={a.busy} run={()=>void a.act(async()=>{const r=await post(`/jobs/${job}/enrol`);await reload();return `${r.started} added to the workflow.`})}>Add them</Confirm></div>}
    {picked.length>0&&<BulkBar ids={picked} rows={data?.rows??[]} done={()=>{setPicked([]);void reload()}} clear={()=>setPicked([])}/>}
    {data&&data.version!==null&&(data.total?table?<Table rows={data.rows} picked={picked} toggle={toggle} open={open}/>:data.versions.filter(v=>v.current||v.stages.some(s=>Object.keys(s.counts).length)).map(v=><section key={v.id} className="space-y-2" aria-label={`Workflow version ${v.number}`}>{data.versions.length>1&&<h2 className="font-semibold text-[15px] tracking-[-0.01em]">Version {v.number}{!v.current&&" (earlier, still running)"}</h2>}
      <div className="flex gap-3 overflow-x-auto pb-3" tabIndex={0} aria-label="Stages">{v.stages.map(s=>{const rows=data.rows.filter(r=>r.stage===s.id),n=Object.values(s.counts).reduce((x,y)=>x+y,0);return <div key={s.id} className={inset+" w-72 shrink-0 space-y-2 !p-3"}><h3 className="font-semibold">{s.name}</h3><p className={muted}>{s.label} · {plural(n,"application")}{s.counts.on_hold?` · ${s.counts.on_hold} on hold`:""}</p>
        {rows.map(r=><PipeCard key={r.id} r={r} picked={picked.includes(r.id)} toggle={()=>toggle(r.id)} open={()=>open(r.application)}/>)}{!rows.length&&<p className={muted}>{n?"None on this page":"Empty"}</p>}</div>})}</div></section>):<Empty>No application fits these filters.</Empty>)}
    {data&&<Pager {...data} go={setPage}/>}</div>;
}
const Facts=({r}:{r:Row})=><>{r.assessment&&<p>Assessment: {nice(r.assessment.status)}{r.assessment.percentage!==null&&`, ${Math.round(r.assessment.percentage)}%`}</p>}{r.interview&&<p>Interview {r.interview.round}: {r.interview.status==="scheduled"?when(r.interview.at):nice(r.interview.status)}{r.interview.response&&r.interview.status==="scheduled"&&` (${r.interview.response})`}</p>}{r.feedback&&<p>Scorecards: {r.feedback.total-r.feedback.open} of {r.feedback.total}</p>}{r.offer&&<p>Offer: {nice(r.offer)}</p>}{r.reviewers.length>0&&<p>Reviewers: {r.reviewers.map(p=>p.name+(p.done?" ✓":"")).join(", ")}</p>}</>;
function PipeCard({r,picked,toggle,open}:{r:Row;picked:boolean;toggle:()=>void;open:()=>void}) {
  return <article className="space-y-1 rounded-lg border border-line bg-surface p-3 text-sm" aria-label={r.candidate.name}><div className="flex items-start justify-between gap-2"><button className="text-left font-medium text-brand-ink underline-offset-4 hover:underline" onClick={open}>{r.candidate.name}</button><input type="checkbox" aria-label={`Select ${r.candidate.name}`} checked={picked} onChange={toggle}/></div>
    {r.state!=="active"&&<State state={r.state}/>}{r.due&&<p>{r.late?<Badge tone="Weak">Overdue since {day(r.due)}</Badge>:`Due ${day(r.due)}`}</p>}<Facts r={r}/></article>;
}
function Table({rows,picked,toggle,open}:{rows:Row[];picked:number[];toggle:(id:number)=>void;open:(id:number)=>void}) {
  return <div className={panel+" overflow-x-auto"}><table className="w-full min-w-[760px] text-left text-sm"><thead className="text-xs text-faint"><tr>{["","Candidate","Stage","State","Deadline","Resume match","Progress"].map((h,i)=><th key={i} scope="col" className="px-2 py-2.5">{h||<span className="sr-only">Select</span>}</th>)}</tr></thead>
    <tbody>{rows.map(r=><tr key={r.id} className="border-t border-line align-top"><td className="px-2 py-2.5"><input type="checkbox" aria-label={`Select ${r.candidate.name}`} checked={picked.includes(r.id)} onChange={()=>toggle(r.id)}/></td><td className="px-2 py-2.5"><button className="font-medium text-brand-ink underline-offset-4 hover:underline" onClick={()=>open(r.application)}>{r.candidate.name}</button></td><td className="px-2 py-2.5">{r.stage_name}</td><td className="px-2 py-2.5"><State state={r.state}/></td><td className="px-2 py-2.5">{r.due?`${day(r.due)}${r.late?" (overdue)":""}`:"None"}</td><td className="px-2 py-2.5">{r.match===null?"Not scored":`${Math.round(r.match)}%`}</td><td className="px-2 py-2.5"><Facts r={r}/></td></tr>)}</tbody></table></div>;
}
type BulkResult={applied:boolean;ready:number;total:number;items:{id:number;name:string|null;ok:boolean;message:string}[]};
function BulkBar({ids,rows,done,clear}:{ids:number[];rows:Row[];done:()=>void;clear:()=>void}) {
  const {can}=useAccess(),[action,setAction]=useState("advance"),[reason,setReason]=useState(""),[r,setR]=useState<BulkResult>(),key=useRef(newKey()),a=useAction();
  const send=(apply:boolean)=>a.act(async()=>{setR(await post("/instances/bulk",{ids,action,reason,key:key.current,apply}) as unknown as BulkResult)});
  const options=[...(can("move")?["advance","hold","resume"]:[]),...(can("decide")?["select","reject"]:[])];
  return <section aria-label="Bulk action" className={panel+" space-y-3"}><p>{plural(ids.length,"application")} selected{rows.length?"":""}</p><div className="flex flex-wrap items-end gap-3"><Pick label="Action" value={action} change={v=>{setAction(v);setR(undefined);key.current=newKey()}}>{options.map(o=><option key={o} value={o}>{names[o]}</option>)}</Pick><div className="min-w-0 flex-1"><Text label="Reason, for the team" value={reason} change={v=>{setReason(v);setR(undefined);key.current=newKey()}} maxLength={1000}/></div>
      <Button className={primary} disabled={a.busy||!options.length} onClick={()=>void send(false)}>Preview</Button><Button variant="outline" onClick={r?.applied?done:clear}>{r?.applied?"Close":"Clear"}</Button></div><ActionState {...a}/>
    {r&&<div role="status" className="space-y-2 text-sm"><p className="font-medium">{r.applied?`${r.ready} of ${r.total} done`:`${r.ready} of ${r.total} can be changed`}</p><ul className="space-y-1">{r.items.map(i=><li key={i.id}>{i.ok?"✓":"✕"} {i.name??"Unknown application"}: {i.message}</li>)}</ul>{!r.applied&&r.ready>0&&<Confirm ask={`${names[action]} for ${r.ready}?`} destructive={action==="reject"} disabled={a.busy} run={()=>void send(true)}>Apply to {r.ready}</Confirm>}</div>}</section>;
}

function Application({id,back}:{id:number;back:()=>void}) {
  const {data,error,busy,reload}=useLoad(()=>hget<Detail>(`/applications/${id}`),`a${id}`),{can}=useAccess(),w=data?.workflow;
  const done=()=>void reload();
  return <div className="space-y-4"><BackButton onClick={back}>Back to pipeline</BackButton><LoadState error={error} loading={!data&&busy&&"Loading application"} retry={done}/>
    {data&&<><section className={panel+" space-y-2"}><div className="flex flex-wrap items-start justify-between gap-3"><div><h2 className="text-[17px] font-semibold tracking-[-0.01em]">{data.candidate.name}</h2><p className={muted}>{data.job.title} · applied {day(data.applied)}</p>{data.contact&&<p className="text-sm">{data.contact.email}{data.contact.phone&&` · ${data.contact.phone}`}</p>}</div><div className="flex flex-wrap items-center gap-2"><State state={w?.state??data.status}/><a className="text-sm font-medium text-brand-ink underline-offset-4 hover:underline" href={`/company/applicants/${id}`}>Applicant page</a></div></div>
        {w?<><ol className="flex flex-wrap gap-2 text-sm" aria-label="Stages">{w.stages.map((s,n)=>{const here=w.stages.findIndex(x=>x.id===w.stage);return <li key={s.id} aria-current={n===here?"step":undefined} className={"rounded-full border px-3 py-1 "+(n===here?"border-brand bg-brand-tint text-brand-ink font-semibold":"border-line-strong")}>{n<here?"✓ ":""}{s.name}</li>})}</ol>
          <p className={muted}>In this stage since {when(w.entered)}{w.due&&`, due ${day(w.due)}`}</p>{w.blockers.length>0&&<div className="rounded-lg bg-warn-tint p-3 text-warn text-sm"><p className="font-medium">Still needed before moving on</p><ul className="list-disc pl-5">{w.blockers.map(b=><li key={b}>{b}</li>)}</ul></div>}<MoveForm w={w} done={done}/></>:<p className={muted}>This application is not in a workflow. Choose a workflow for the vacancy and add earlier applications on the board.</p>}</section>
      <div className="grid items-start gap-4 lg:grid-cols-2">{w&&<Tests d={data} done={done}/>}{w&&<Reviews d={data} done={done}/>}
        <section className={panel+" space-y-3"}><h2 className="font-semibold text-[15px] tracking-[-0.01em]">Interviews</h2>{data.interviews.length?<div className="divide-y divide-line">{data.interviews.map(i=><MeetingCard key={i.id} i={i} done={done}/>)}</div>:<p className={muted}>None yet.</p>}{can("interviews")&&<a className="text-sm font-medium text-brand-ink underline-offset-4 hover:underline" href={`/company/interview?view=book&application=${id}`}>Schedule an interview</a>}</section>
        {data.feedback&&<section className={panel+" space-y-3"}><h2 className="font-semibold text-[15px] tracking-[-0.01em]">Scorecards</h2><FeedbackView f={data.feedback}/></section>}
        <Notes d={data} done={done}/>
        {(data.offer||w?.state==="selected"||data.status==="accepted")&&can("offers")&&<section className={panel+" space-y-3"}><h2 className="font-semibold text-[15px] tracking-[-0.01em]">Offer</h2>{data.offer?<p className="text-sm"><State state={data.offer.status}/> <a className="font-medium text-brand-ink underline-offset-4 hover:underline" href={`/company/offers?id=${data.offer.id}`}>Open offer</a></p>:<a className="text-sm font-medium text-brand-ink underline-offset-4 hover:underline" href={`/company/offers?application=${id}`}>Prepare an offer</a>}</section>}
        <section className={panel+" space-y-2 lg:col-span-2"}><h2 className="font-semibold text-[15px] tracking-[-0.01em]">History</h2><ol className="space-y-2 text-sm">{data.history.map(h=><li key={h.id} className="border-l-2 border-brand pl-3">{when(h.at)} · <b>{nice(h.action)}</b>{h.target&&h.source!==h.target&&`: ${h.source?`${h.source} → `:""}${h.target}`} · {h.by}{h.reason&&<><br/>{h.reason}</>}</li>)}{!data.history.length&&<li className={muted}>No events yet.</li>}</ol></section></div></>}</div>;
}
function MoveForm({w,done}:{w:NonNullable<Detail["workflow"]>;done:()=>void}) {
  const {can}=useAccess(),[reason,setReason]=useState(""),[to,setTo]=useState(""),[over,setOver]=useState(false),a=useAction(),here=w.stages.findIndex(s=>s.id===w.stage);
  if(!w.actions.length) return null;
  const send=(action:string)=>a.act(async()=>{await post(`/instances/${w.id}/move`,{action,reason,to:action==="return"?Number(to):null,key:newKey(),revision:w.revision,override:over&&["advance","select"].includes(action)});done();window.setTimeout(done,3000);return "Saved."});    // The second look shows what the automatic steps set up.
  return <div className="space-y-3 border-t border-line pt-3"><Text label="Reason, for the team only" value={reason} change={setReason} rows={2} maxLength={1000}/>
    {w.blockers.length>0&&can("decide")&&<Check label="Move on although something is missing. A reason is needed and recorded." value={over} change={setOver}/>}
    {w.actions.includes("return")&&here>0&&<Pick label="Stage to return to" value={to} change={setTo}><option value="">Choose a stage</option>{w.stages.slice(0,here).map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</Pick>}
    <div className="flex flex-wrap gap-2">{w.actions.map(x=><Confirm key={x} ask={x==="reject"?"Reject this candidate? They will be told that the application is closed.":`${names[x]}?`} destructive={x==="reject"} disabled={a.busy||x==="return"&&!to} run={()=>void send(x)}>{names[x]??nice(x)}</Confirm>)}</div><ActionState {...a}/></div>;
}
function Tests({d,done}:{d:Detail;done:()=>void}) {
  const w=d.workflow!,{can}=useAccess(),a=useAction(),all=useAssessments(),[id,setId]=useState(""),[closes,setCloses]=useState(""),[note,setNote]=useState("");
  const testing=["mcq","aptitude","coding","practical"].includes(w.stages.find(s=>s.id===w.stage)?.kind??""),here=d.tests.filter(t=>t.stage===w.stage),last=here[here.length-1];
  const waiting=d.tests.some(t=>t.status==="submitted"&&t.percentage===null);
  useEffect(()=>{if(!waiting) return;const timer=window.setInterval(done,3000);return ()=>window.clearInterval(timer)});
  const run=(path:string,body:unknown,text:string)=>void a.act(async()=>{await post(path,body);setNote("");done();return text});
  if(!d.tests.length&&!testing) return null;
  const until=closes?toUtc(closes):null;
  return <section className={panel+" space-y-3"}><h2 className="font-semibold text-[15px] tracking-[-0.01em]">Assessments</h2>{d.tests.map(t=><div key={t.id} className={inset+" space-y-1 !p-3 text-sm"}><p className="flex flex-wrap items-center gap-2 font-medium">{t.title}{t.attempt>1&&` (attempt ${t.attempt})`}<State state={t.status}/></p><p className={muted}>{t.closes?`Open until ${when(t.closes)}`:"No closing time"}{t.finished&&` · submitted ${when(t.finished)}`}</p>{t.percentage!==null?<p>Result: {Math.round(t.percentage)}%</p>:t.status==="submitted"&&<p role="status">The result is being calculated. Wait for it before you review.</p>}{t.note&&<p>{t.reviewed_by}: {t.note}</p>}</div>)}
    {can("assessments")&&testing&&w.state==="active"&&<div className="space-y-3"><Text label="Note or reason" value={note} change={setNote} maxLength={500}/><Text label="Closing time" type="datetime-local" value={closes} change={setCloses}/>
      {last?.status==="submitted"&&<div className="flex flex-wrap gap-2"><Confirm ask="Mark as passed?" run={()=>run(`/tests/${last.id}/review`,{passed:true,note},"Marked as passed.")}>Mark as passed</Confirm><Confirm ask="Mark as not passed? The application is not rejected by this." run={()=>run(`/tests/${last.id}/review`,{passed:false,note},"Marked as not passed.")}>Mark as not passed</Confirm></div>}
      {last&&["assigned","missed"].includes(last.status)&&<Button size="sm" variant="outline" disabled={!until||note.trim().length<3||a.busy} onClick={()=>run(`/tests/${last.id}/extend`,{closes:until,reason:note},"New closing time saved.")}>Extend the closing time</Button>}
      {(!last||["not_passed","missed"].includes(last.status))&&<div className="flex flex-wrap items-end gap-2"><Pick label="Assessment" value={id} change={setId}><option value="">Choose an assessment</option>{all.data?.map(x=><option key={x.id} value={x.id}>{x.title}</option>)}</Pick>
        {!last?<Button size="sm" className={primary} disabled={!id||a.busy} onClick={()=>run(`/instances/${w.id}/assessment`,{assessment:Number(id),closes:until},"Assessment assigned.")}>Assign</Button>:can("decide")&&<Button size="sm" className={primary} disabled={!id||note.trim().length<3||a.busy} onClick={()=>run(`/instances/${w.id}/retake`,{assessment:Number(id),closes:until,reason:note},"Another attempt was given.")}>Give another attempt</Button>}</div>}</div>}<ActionState {...a}/></section>;
}
function Reviews({d,done}:{d:Detail;done:()=>void}) {
  const w=d.workflow!,{can}=useAccess(),people=useReviewers(),a=useAction(),now=d.reviews.filter(r=>r.stage===w.stage),[pick,setPick]=useState<number[]>(now.map(r=>r.reviewer.id));
  return <section className={panel+" space-y-3"}><h2 className="font-semibold text-[15px] tracking-[-0.01em]">Reviewers</h2>{now.length?<ul className="space-y-2 text-sm">{now.map(r=><li key={r.id}><b>{r.reviewer.name}</b> · {r.status==="done"?"finished":`waiting${r.due?`, due ${day(r.due)}`:""}`}{r.note&&<p className="whitespace-pre-wrap">{r.note}</p>}</li>)}</ul>:<p className={muted}>Nobody is assigned to this stage.</p>}
    {can("move")&&w.state==="active"&&people.data&&<><PeopleBox people={people.data} value={pick} change={setPick}/><Button size="sm" variant="outline" disabled={a.busy} onClick={()=>void a.act(async()=>{await put(`/instances/${w.id}/reviewers`,{users:pick});done();return "Reviewers saved."})}>Save reviewers</Button></>}<ActionState {...a}/></section>;
}
const PeopleBox=({people,value,change}:{people:Named[];value:number[];change:(v:number[])=>void})=><div className="flex flex-wrap gap-3">{people.map(p=><Check key={p.id} label={p.name} value={value.includes(p.id)} change={on=>change(on?[...value,p.id]:value.filter(x=>x!==p.id))}/>)}</div>;
function Notes({d,done}:{d:Detail;done:()=>void}) {
  const [body,setBody]=useState(""),[shared,setShared]=useState(false),a=useAction();
  return <section className={panel+" space-y-3"}><h2 className="font-semibold text-[15px] tracking-[-0.01em]">Notes and feedback</h2>{d.notes.map(n=><div key={n.id} className={inset+" !p-3 text-sm"}><p className="whitespace-pre-wrap">{n.body}</p><p className={muted}>{n.by} · {when(n.at)} · {n.shared?"shared with the candidate":"internal"}</p></div>)}
    <form className="space-y-2" onSubmit={e=>{e.preventDefault();void a.act(async()=>{await post(`/applications/${d.application}/notes`,{body,shared});setBody("");setShared(false);done();return "Added."})}}><Text label="New note" value={body} change={setBody} rows={3} maxLength={4000}/><Check label="Share with the candidate as feedback" value={shared} change={setShared}/><Button size="sm" className={primary} disabled={!body.trim()||a.busy}>{shared?"Share feedback":"Add internal note"}</Button></form><ActionState {...a}/></section>;
}
