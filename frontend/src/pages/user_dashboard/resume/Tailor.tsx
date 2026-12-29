import {useState} from "react";
import {Button} from "@/components/ui/button";
import {api} from "../../../lib/api";
import {TargetPick} from "./JobMatch";
import {ActionState,Badge,Consent,Gaps,LoadState,Proofs,StateBadge,VersionPick,day,field,get,inset,muted,panel,plural,primary,quiet,root,useAction,useLoad,type Detail,type Proof,type State,type Target,type Version} from "./shared";

type Suggestion={id:number;kind:string;before:string;after:string;reason:string;effect:"wording"|"order"|"evidence";origin:string;decision:"pending"|"accepted"|"rejected";edited:string|null;editable:boolean;warnings:string[];evidence:Proof[]};
type Session={id:number;status:"open"|"applied"|"discarded";result:number|null;created:string;version:{id:number;name:string;revision:number;current:number};target:Target;suggestions:Suggestion[];
  notes:{ai?:string;gaps:{requirement:string;topic:string|null;projects:{key:string;title:string}[]}[];unsettled:{requirement:string;state:State;reason:string}[];questions:{where:string;excerpt:string;text:string}[]}};
type Figures={ats:number|null;semantic:number|null;covered:number;evidenced:number;total:number;checks:number;known:number};
type Sim={before:Figures;after:Figures;moves:{text:string;before:State;after:State}[];gaps:string[];explanation:string};
const kinds:Record<string,string>={spelling:"Skill name",add_skill:"Add a skill you have evidence for",skill_order:"Skill order",project_order:"Project order",bullet_order:"Bullet order",remove_repeat:"Remove a repeat",bullet:"Bullet wording",add_project:"Add a project",summary:"Summary"};
const effects={wording:"Wording only",order:"Order only",evidence:"Adds evidence"};

function Change({s,open,decide}:{s:Suggestion;open:boolean;decide:(decision:Suggestion["decision"],edited?:string)=>void}) {
  const [text,setText]=useState<string>();
  const box="min-w-0 whitespace-pre-wrap rounded-lg border border-line p-3 text-sm";
  return <li className={panel+" space-y-3"}><div className="flex flex-wrap items-center gap-2"><h3 className="font-semibold">{kinds[s.kind]??s.kind}</h3><Badge>{effects[s.effect]}</Badge>{s.origin==="ai"&&<Badge>AI wording</Badge>}{s.decision!=="pending"&&<Badge tone={s.decision==="accepted"?"Strong":""}>{s.decision==="accepted"?"Accepted":"Rejected"}</Badge>}</div>
    <p className="text-sm">{s.reason}</p><div className="grid gap-3 sm:grid-cols-2"><div><p className={muted}>Now</p><div className={box}>{s.before||"Nothing"}</div></div><div><p className={muted}>Suggested{s.edited?", edited by you":""}</p>
      {text===undefined?<div className={box}>{s.edited||s.after||"Removed"}</div>:<textarea aria-label="Edit suggestion" className={field} rows={4} value={text} onChange={e=>setText(e.target.value)}/>}</div></div>
    {s.warnings.length>0&&<div role="alert" className="rounded-lg border border-warn/50 p-3 text-sm"><p className="font-medium">Your edit says more than your evidence. Keep it only if it is true.</p><ul className="list-disc pl-5">{s.warnings.map(w=><li key={w}>{w}</li>)}</ul></div>}
    <Proofs items={s.evidence}/>{open&&<div className="flex flex-wrap gap-2">{text!==undefined?<><Button size="sm" className={primary} disabled={!text.trim()} onClick={()=>{decide("accepted",text);setText(undefined)}}>Accept edited text</Button><Button size="sm" variant="outline" className={quiet} onClick={()=>setText(undefined)}>Cancel</Button></>:<>
      {s.decision!=="accepted"&&<Button size="sm" className={primary} onClick={()=>decide("accepted",s.edited??undefined)}>Accept</Button>}{s.decision!=="rejected"&&<Button size="sm" variant="outline" className={quiet} onClick={()=>decide("rejected")}>Reject</Button>}
      {s.decision!=="pending"&&<Button size="sm" variant="outline" className={quiet} onClick={()=>decide("pending",s.edited??undefined)}>Undo</Button>}{s.editable&&<Button size="sm" variant="outline" className={quiet} onClick={()=>setText(s.edited??s.after)}>Edit</Button>}</>}</div>}</li>;
}

function Simulator({data}:{data:Sim}) {
  const pair=(b:string|number,a:string|number)=>b===a?`${b}, no change`:`${b} → ${a}`,pct=(n:number|null)=>n===null?"No data":n+"%";
  const rows=[["Requirements named",pair(`${data.before.covered} of ${data.before.total}`,`${data.after.covered} of ${data.after.total}`)],["Requirements shown by work",pair(`${data.before.evidenced} of ${data.before.total}`,`${data.after.evidenced} of ${data.after.total}`)],["ATS check",pair(pct(data.before.ats),pct(data.after.ats))],
    ["Semantic similarity",pair(pct(data.before.semantic),pct(data.after.semantic))],["Quality checks met",pair(`${data.before.checks} of ${data.before.known}`,`${data.after.checks} of ${data.after.known}`)]];
  return <div className="space-y-3"><dl className="grid gap-3 sm:grid-cols-2">{rows.map(([k,v])=><div key={k} className={inset}><dt className={muted}>{k}</dt><dd className="font-semibold">{v}</dd></div>)}</dl><p className="text-sm">{data.explanation}</p>
    {data.moves.length>0&&<ul className="space-y-1 text-sm">{data.moves.map(m=><li key={m.text} className="flex flex-wrap items-center gap-2">{m.text}: <StateBadge state={m.before}/>→<StateBadge state={m.after}/></li>)}</ul>}{data.gaps.length>0&&<p className="text-sm">Still missing: {data.gaps.join(", ")}.</p>}</div>;
}

export function Tailor({versions,version,target,session,open,done}:{versions:Version[];version?:number;target?:number;session?:number;open:(id?:number)=>void;done:(version:number)=>void}) {
  const usable=versions.filter(v=>v.status==="active");
  const [vid,setVid]=useState(version??usable[0]?.id??0);
  const [ai,setAi]=useState(false);
  const [sim,setSim]=useState<Sim>();
  const [name,setName]=useState<string>();
  const list=useLoad(()=>get<{id:number;status:Session["status"];version:string;target:string;created:string}[]>("/tailorings"),"list");
  const {data,setData,error,reload}=useLoad(async()=>session?get<Session>("/tailorings/"+session):undefined,String(session));
  const action=useAction();
  const start=async(t:{id:number})=>{const s=await api.post<Session>(root+"/tailorings",{version:vid,target:t.id,allow_ai:ai});setSim(undefined);setName(undefined);void list.reload();open(s.id)};
  if(!usable.length&&!session) return <section className={panel}>Add a resume first. Then you can tailor it to a job.</section>;
  if(!session) return <div className="space-y-4"><section className={panel+" space-y-3"}><h2 className="text-lg font-semibold">Tailor a resume to a job</h2><p className={muted}>Suggestions use only your resume and your RecruitO evidence. You accept or reject each one, and the result is a new version. Your original stays as it is.</p>
      <VersionPick versions={versions} value={vid} change={setVid}/><Consent value={ai} change={setAi} what="Your summary, bullet points and project names are sent for rewording. Contact details are not."/>
      {target?<Button className={primary} disabled={!!action.busy} onClick={()=>void action.run("Preparing suggestions",()=>start({id:target}))}>Suggest changes for the checked job</Button>:<TargetPick busy={!!action.busy} button="Suggest changes" ready={start}/>}<ActionState {...action}/></section>
    {!!list.data?.length&&<section className={panel+" space-y-2"}><h2 className="text-lg font-semibold">Earlier sessions</h2><ul className="space-y-2 text-sm">{list.data.map(s=><li key={s.id} className="flex flex-wrap items-center gap-2"><button type="button" className="underline" onClick={()=>open(s.id)}>{s.version} for {s.target}</button><Badge>{s.status}</Badge><span className={muted}>{day(s.created)}</span></li>)}</ul></section>}</div>;
  if(!data) return <LoadState error={error} loading={!error&&"Opening suggestions…"} retry={reload}/>;
  const editing=data.status==="open",base=`${root}/tailorings/${data.id}`,accepted=data.suggestions.filter(s=>s.decision==="accepted").length;
  const decide=(s:Suggestion,decision:Suggestion["decision"],edited?:string)=>void action.run("Saving",async()=>{setData(await api.put<Session>(`${base}/suggestions/${s.id}`,{decision,...(edited!==undefined&&s.editable?{edited}:{})}));setSim(undefined)});
  return <div className="space-y-4"><Button variant="outline" className={quiet} onClick={()=>open()}>All tailoring</Button>
    <section className={panel+" space-y-3"}><h2 className="text-lg font-semibold">{data.version.name} for {data.target.title}</h2><p className="text-sm">{plural(data.suggestions.length,"suggestion")}, {accepted} accepted. {data.notes.ai}</p>
      {data.version.current!==data.version.revision&&editing&&<p className={muted}>You edited this resume after the session started. The new version will be based on the earlier text.</p>}
      {editing?<><div className="flex flex-wrap items-end gap-3"><Button variant="outline" className={quiet} disabled={!accepted||!!action.busy} onClick={()=>void action.run("Calculating",async()=>{setSim(await api.post<Sim>(base+"/simulate",{}))})}>Show before and after</Button>
          <label className="block flex-1 text-sm">Name of the new version<input className={field} name="version" maxLength={100} value={name??`${data.version.name} for ${data.target.title}`.slice(0,100)} onChange={e=>setName(e.target.value)}/></label>
          <Button className={primary} disabled={!accepted||!!action.busy||name?.trim()===""} onClick={()=>void action.run("Creating version",async()=>{const v=await api.post<Detail>(base+"/apply",{name:name??`${data.version.name} for ${data.target.title}`.slice(0,100)});done(v.id)})}>Create new version</Button>
          <Button variant="outline" className={quiet} disabled={!!action.busy} onClick={()=>{if(window.confirm("Close this session without a new version?")) void action.run("Closing",async()=>{setData(await api.post<Session>(base+"/discard",{}));void list.reload()})}}>Discard session</Button></div>{sim&&<Simulator data={sim}/>}</>:
        <p className="text-sm">This session is {data.status}. {data.result&&<button type="button" className="underline" onClick={()=>done(data.result!)}>Open the new version</button>}</p>}<ActionState {...action}/></section>
    {!data.suggestions.length&&<p className={panel}>No change is supported by your evidence for this job.</p>}<ul className="space-y-4">{data.suggestions.map(s=><Change key={s.id} s={s} open={editing&&!action.busy} decide={(d,e)=>decide(s,d,e)}/>)}</ul>
    {data.notes.gaps.length>0&&<section className={panel+" space-y-2"}><h2 className="text-lg font-semibold">Genuine gaps</h2><p className={muted}>You have no evidence for these, so nothing was suggested.</p><Gaps items={data.notes.gaps}/></section>}
    {data.notes.unsettled.length>0&&<section className={panel+" space-y-2"}><h2 className="text-lg font-semibold">Check these yourself</h2><ul className="space-y-2 text-sm">{data.notes.unsettled.map(u=><li key={u.requirement}><b>{u.requirement}</b> <StateBadge state={u.state}/> {u.reason}</li>)}</ul></section>}
    {data.notes.questions.length>0&&<section className={panel+" space-y-2"}><h2 className="text-lg font-semibold">Questions only you can answer</h2><ul className="space-y-2 text-sm">{data.notes.questions.map((q,i)=><li key={i} className={inset+" !p-3"}><p className={muted}>{q.where}: “{q.excerpt}”</p><p>{q.text}</p></li>)}</ul><a className="text-sm underline" href="/dashboard/resume?view=bullets">Answer in the bullet generator</a></section>}
  </div>;
}
