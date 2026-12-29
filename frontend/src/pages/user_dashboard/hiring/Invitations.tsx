import {useEffect,useState} from "react";
import {useNavigate} from "react-router-dom";
import {PageHeader} from "../../../components/system";
import {button} from "../../../components/system/styles";
import {ActionState,Check,Confirm,Empty,LoadState,Pick,State,day,hget,muted,panel,post,put,useAction,useLoad,useView,type Named} from "../../company_dashboard/hiring/shared";
import {Thread,type Invitation as Sent} from "../../company_dashboard/hiring/Discover";
type Invitation=Omit<Sent,"candidate"|"contact"|"sender">;

export default function Invitations() {
  const {data,error,busy,reload}=useLoad(()=>hget<Invitation[]>("/me/invitations"),"invitations"),{params}=useView(["all"] as const),focus=Number(params.get("id"));
  const resumes=useLoad(()=>hget<{choices:{resumes:Named[]}}>("/me/discovery").then(d=>d.choices.resumes),"resumes");
  const rows=[...(data??[])].sort((x,y)=>Number(y.id===focus)-Number(x.id===focus));
  return <div className="max-w-5xl space-y-6 text-ink [overflow-wrap:anywhere]"><PageHeader title="Company Invitations" text="An invitation is not an application. You decide whether to answer, share your contact details and apply."/>
    <LoadState error={error} loading={!data&&busy&&"Loading invitations"} retry={()=>void reload()}/>{data&&(rows.length?rows.map(i=><Card key={`${i.id}-${i.status}-${i.contact_shared}`} i={i} resumes={resumes.data??[]} reload={reload}/>):<Empty>No invitation yet. Companies can invite you when you make your profile discoverable. <a className="underline" href="/dashboard/discoverability">Discoverability settings</a></Empty>)}</div>;
}
function Card({i,resumes,reload}:{i:Invitation;resumes:Named[];reload:()=>Promise<void>}) {
  const a=useAction(),nav=useNavigate(),[contact,setContact]=useState(false),[resume,setResume]=useState("");
  useEffect(()=>{if(!i.viewed&&i.status==="pending") void post(`/me/invitations/${i.id}/view`).catch(()=>{})},[i.id,i.viewed,i.status]);
  const answer=(accept:boolean)=>void a.act(async()=>{await post(`/me/invitations/${i.id}/answer`,{accept,contact:accept&&contact,resume:accept?Number(resume)||null:null});await reload()});
  return <article className={panel+" space-y-3"} aria-label={`Invitation from ${i.company.name}`}><div className="flex flex-wrap items-start justify-between gap-2"><div><h2 className="text-[17px] font-semibold tracking-[-0.01em]">{i.job.title}</h2><p className={muted}>{i.company.name}{i.job.location&&` · ${i.job.location}`}{i.job.type&&` · ${i.job.type}`} · received {day(i.created)}{i.status==="pending"&&`, open until ${day(i.expires)}`}</p></div><State state={i.status}/></div>
    <Thread other={i.company.name} i={{...i,thread:i.thread}} act={async body=>{await post(`/me/invitations/${i.id}/messages`,{body});await reload()}}/>
    {!i.job.open&&<p className="text-sm">This vacancy is closed now.</p>}
    {i.status==="pending"&&<div className="space-y-3 border-t border-line pt-3"><Check label={`Share my email address and phone number with ${i.company.name}`} value={contact} change={setContact}/><Pick label="Resume version to share (optional)" value={resume} change={setResume}><option value="">Only what my profile shares</option>{resumes.map(r=><option key={r.id} value={r.id}>{r.name}</option>)}</Pick>
      <div className="flex flex-wrap gap-2"><Confirm ask="Tell the company that you are interested? This does not apply yet." disabled={a.busy} run={()=>answer(true)}>I am interested</Confirm><Confirm ask="Decline this invitation?" disabled={a.busy} run={()=>answer(false)}>Decline</Confirm></div></div>}
    {i.status==="accepted"&&<div className="flex flex-wrap items-center gap-3">{i.application?<a className="text-sm underline" href={`/dashboard/applications?track=${i.application}`}>Track your application</a>:i.job.open&&<button type="button" className={button.primary} onClick={()=>nav(`/dashboard/jobs?job=${i.job.id}`)}>Open the vacancy and apply</button>}<Check label="Company sees my contact details" value={i.contact_shared} disabled={a.busy} change={on=>void a.act(async()=>{await put(`/me/invitations/${i.id}/contact`,{on});await reload()})}/></div>}
    <Confirm ask={`Block ${i.company.name}? It can no longer find or invite you.`} destructive disabled={a.busy} run={()=>void a.act(async()=>{await post(`/me/companies/${i.company.id}/block`);await reload();return "Blocked."})}>Block company</Confirm><ActionState {...a}/></article>;
}
