import {useState,type FormEvent} from "react";
import {Button} from "@/components/ui/button";
import {api} from "../../../lib/api";
import {ActionState,Badge,Citations,LoadState,Resources,day,field,get,inset,muted,panel,primary,useAction,useLoad,usePoll,type Citation,type Job,type Project,type Resource} from "./shared";

type Session={id:number;objective:string;question:string|null;status:"queued"|"running"|"waiting"|"done"|"failed"|"stopped";reason:string|null;calls:number;limits:{steps:number;calls:number};job:Job;
  steps:{seq:number;tool:string;summary:string;status:string;chosen:string;attempts:number;ms:number}[];
  result:{lines:string[];actions:{kind:string;id?:number;label:string}[];resources:Resource[];citations:Citation[];explanation:{text:string;citations:number[]}|null}|null};
type History={sessions:{id:number;objective:string;question:string|null;status:string;created:string}[];proposals:{id:number;kind:string;title:string;reason:string;status:string}[];
  messages:{id:number;role:string;content:string;citations:Citation[];basis:string}[]};
const names:Record<string,string>={queued:"Waiting",running:"Working",waiting:"Waiting for your decision",done:"Finished",failed:"Failed",stopped:"Stopped"};
const goals=[["next","Plan my next step"],["gaps","Find my skill gaps"],["report","Assess my project"],["viva","Prepare me for the viva"]] as const;
const examples=["Which milestones are incomplete?","Which functions implement the main algorithm?","What technical concepts should I prepare for an interview?"];

export function Mentor({project,milestone,go,changed}:{project:Project;milestone?:number;go:(tab:string,id?:number)=>void;changed:()=>Promise<void>}) {
  const base=`/${project.id}/mentor`;
  const past=useLoad(()=>get<History>(base),base);
  const [selected,setSelected]=useState<number>();
  const id=selected??past.data?.sessions[0]?.id;
  const session=useLoad(()=>id?get<Session>(`${base}/${id}`):Promise.resolve(undefined),`${base}/${id}`);
  const action=useAction();
  const [question,setQuestion]=useState("");
  const [review,setReview]=useState(milestone??project.milestones.find(m=>!m.locked&&!m.demonstrated)?.id??project.milestones[0]?.id);
  const working=!!session.data&&["queued","running"].includes(session.data.status);
  usePoll(working,async()=>{await session.reload();await past.reload()},1000);
  const ready=["active","completed"].includes(project.status);
  const start=(body:object)=>action.run("Asking the mentor",async()=>{const r=await api.post<{id:number}>("/projects"+base,body);setSelected(r.id);setQuestion("");await past.reload()});
  const ask=(objective:"ask"|"debug")=>void start({objective,question});
  const decide=(n:number,accept:boolean)=>action.run("Saving your decision",async()=>{const r=await api.post<{message:string}>(`/projects/${project.id}/proposals/${n}`,{accept});await Promise.all([past.reload(),session.reload(),changed()]);return r.message});
  const open=past.data?.proposals.filter(p=>p.status==="proposed")??[];
  return <div className="space-y-4">
    <section className={panel+" space-y-3"}><h2 className="text-lg font-semibold">AI Project Mentor</h2>
      <p className={muted}>The mentor reads your milestones, submissions, evidence and linked code with a fixed set of tools. It guides you, shows each step, and changes nothing without your approval.</p>
      <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1" checked={project.ai} disabled={!!action.busy||project.status==="archived"} onChange={e=>{const allowed=e.target.checked;void action.run("Saving",async()=>{await api.put(`/projects/${project.id}/ai`,{allowed});await changed()})}}/>
        <span>Allow AI wording and comments. Your questions, submissions and project facts are then sent to the configured AI provider. Repository code is sent only for repositories you allow separately. Everything works without this.</span></label>
      {!ready?<p className={inset+" text-sm"}>Start the project to use the mentor.</p>:<fieldset disabled={!!action.busy||working} className="space-y-3">
        <div className="flex flex-wrap gap-2">{goals.map(([k,l])=><Button key={k} variant="outline" onClick={()=>void start({objective:k})}>{l}</Button>)}</div>
        <div className="flex flex-wrap items-end gap-2 text-sm"><label className="min-w-0 flex-1 basis-52">Milestone<select className={field} value={review} onChange={e=>setReview(+e.target.value)}>{project.milestones.map(m=><option key={m.id} value={m.id}>{m.title}</option>)}</select></label><Button variant="outline" onClick={()=>void start({objective:"review",milestone:review})}>Review this milestone</Button></div>
        <form onSubmit={(e:FormEvent)=>{e.preventDefault();ask("ask")}} className="space-y-2 text-sm"><label className="block">Ask about your project, or describe a problem<textarea className={field} rows={3} required minLength={3} maxLength={1000} value={question} onChange={e=>setQuestion(e.target.value)}/></label>
          <div className="flex flex-wrap gap-2">{examples.map(x=><button type="button" key={x} className="rounded-md bg-sunken px-2 py-1 text-left text-xs text-ink" onClick={()=>setQuestion(x)}>{x}</button>)}</div>
          <div className="flex flex-wrap gap-2"><Button type="submit" className={primary}>Ask</Button><Button type="button" variant="outline" disabled={question.trim().length<3} onClick={()=>ask("debug")}>Help me debug this</Button></div></form></fieldset>}
      <ActionState {...action}/>
    </section>
    {open.length>0&&<section className={panel+" space-y-3"}><h2 className="font-semibold">Suggestions for you to decide</h2>{open.map(p=><article key={p.id} className={inset+" space-y-2 text-sm"}><p className="font-medium">{p.title}</p><p>{p.reason}</p>
      <div className="flex flex-wrap gap-2"><Button size="sm" className={primary} disabled={!!action.busy} onClick={()=>void decide(p.id,true)}>{p.kind==="revision"?"Add to Revision Center":p.kind==="topic"?"Add to career goal":"Add task"}</Button><Button size="sm" variant="outline" disabled={!!action.busy} onClick={()=>void decide(p.id,false)}>Dismiss</Button></div></article>)}</section>}
    <LoadState error={past.error||session.error} loading={!past.data&&"Loading mentor history…"} retry={()=>{void past.reload();void session.reload()}}/>
    {past.data&&!id&&<p className="text-sm text-soft">No mentor sessions yet. Choose an option above.</p>}
    {session.data&&<Answer s={session.data} go={go} stop={()=>void action.run("Stopping",async()=>{await api.post(`/projects${base}/${session.data!.id}/stop`);await session.reload()})}/>}
    {!!past.data?.sessions.length&&past.data.sessions.length>1&&<details className={panel+" text-sm"}><summary className="cursor-pointer font-medium">Earlier sessions</summary><ul className="mt-2 space-y-1">{past.data.sessions.map(s=><li key={s.id}><button type="button" className="text-left underline" onClick={()=>setSelected(s.id)}>{s.objective}{s.question&&`: ${s.question.slice(0,80)}`}</button> <span className={muted}>{names[s.status]} · {day(s.created)}</span></li>)}</ul></details>}
  </div>;
}

function Answer({s,go,stop}:{s:Session;go:(tab:string,id?:number)=>void;stop:()=>void}) {
  const working=["queued","running"].includes(s.status);
  return <section aria-live="polite" className={panel+" space-y-3"}><div className="flex flex-wrap items-center gap-2"><h2 className="font-semibold">{s.objective}</h2><Badge>{names[s.status]}</Badge>{working&&<Button size="sm" variant="outline" onClick={stop}>Stop</Button>}</div>
    {s.question&&<p className="text-sm">{s.question}</p>}
    {working&&<p role="status" className="text-sm">{s.steps[s.steps.length-1]?.summary??"Starting…"}</p>}
    {s.status==="failed"&&<p role="alert" className="text-sm">{s.reason} Start it again when you are ready.</p>}
    {s.result&&<>{s.result.explanation&&<div className={inset}><p className="whitespace-pre-wrap">{s.result.explanation.text}</p><p className={muted+" mt-1"}>AI wording, checked against the sources below.</p></div>}
      <ul className="list-disc space-y-1 pl-5 text-sm">{s.result.lines.map((l,i)=><li key={i}>{l}</li>)}</ul><Citations items={s.result.citations}/><Resources items={s.result.resources}/>
      {s.result.actions.length>0&&<div className="flex flex-wrap gap-2">{s.result.actions.map(a=><Button key={a.kind+a.label} variant="outline" onClick={()=>go({milestone:"roadmap",github:"github",viva:"viva",evaluation:"evaluation"}[a.kind]??"overview",a.id)}>{a.label}</Button>)}</div>}</>}
    {s.steps.length>0&&<details className="text-sm"><summary className="cursor-pointer font-medium">What the mentor did ({s.steps.length} step{s.steps.length>1?"s":""})</summary><ol className="mt-2 list-decimal space-y-1 pl-5">{s.steps.map(x=><li key={x.seq}><strong>{x.tool}</strong>{x.status==="failed"&&" (failed)"}: {x.summary}<span className={muted}>{x.attempts>1&&` ${x.attempts} attempts.`}{x.chosen==="model"&&" Chosen by the AI model from the allowed tools."}</span></li>)}</ol>
      <p className={muted+" mt-2"}>{s.reason} {s.calls} of at most {s.limits.calls} AI calls used.</p></details>}
  </section>;
}
