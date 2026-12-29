import {useState,type FormEvent} from "react";
import {Check,ChevronDown,Lock} from "lucide-react";
import {Button} from "@/components/ui/button";
import {Panel,Tag,type Tone} from "../../../components/system";
import {cn} from "@/lib/utils";
import {api} from "../../../lib/api";
import {ActionState,Badge,LoadState,Resources,day,field,get,inset,lines,muted,primary,upNext,useAction,useLoad,type Milestone,type Project,type Review} from "./shared";

const tone:Record<string,string>={demonstrated:"Strong",partial:"Developing",needs_improvement:"Weak",missing:"Weak"};
const tags:Record<string,Tone>={demonstrated:"good",partial:"info",needs_improvement:"warn",missing:"warn"};
const states={demonstrated:"Shown",partial:"Partly shown",missing:"Not shown"};

export function Milestones({project,focus,changed,ask}:{project:Project;focus?:number;changed:()=>Promise<void>;ask:(m:number)=>void}) {
  const first=upNext(project)?.id;
  const [open,setOpen]=useState(focus??first);
  return <Panel aria-label="Milestones"><ol className="divide-y divide-line">{project.milestones.map((m,i)=>{const shown=open===m.id,waiting=m.needs.filter(n=>!n.done);return <li key={m.id}>
    <button type="button" className="rc-focus flex w-full items-start gap-3.5 rounded-xl px-5 py-4 text-left" aria-expanded={shown} onClick={()=>setOpen(shown?undefined:m.id)}>
      <span aria-hidden className={cn("grid size-7 shrink-0 place-items-center rounded-full border-2 text-xs font-semibold tabular-nums",m.demonstrated?"border-good bg-good text-surface":m.id===first?"border-brand bg-brand text-on-brand":"border-line-strong text-soft")}>{m.demonstrated?<Check size={14} strokeWidth={3}/>:m.locked?<Lock size={13}/>:i+1}</span>
      <span className="min-w-0 flex-1 pt-0.5"><span className="flex flex-wrap items-center gap-x-2.5 gap-y-1"><span className="text-[15px] font-medium"><span className="sr-only">{i+1}. </span>{m.title}</span>
        {m.demonstrated?<Tag tone="good">Evidence shown</Tag>:m.review?<Tag tone={tags[m.review.status]}>{m.review.label}</Tag>:m.id===first?<Tag tone="brand">Next</Tag>:null}{m.reported&&<Tag>Marked done by you</Tag>}</span>
        <span className="mt-0.5 block text-sm text-soft">About {Math.round(m.minutes/6)/10} hours{m.locked&&waiting.length>0&&` · Locked until ${waiting.map(n=>n.title).join(" and ")} is done`}</span></span>
      <ChevronDown size={18} aria-hidden className={cn("mt-1 shrink-0 text-faint transition-transform motion-reduce:transition-none",shown&&"rotate-180")}/>
    </button>
    {shown&&<div className="px-5 pb-5 sm:pl-[62px]"><Stage project={project} m={m} changed={changed} ask={()=>ask(m.id)}/></div>}
  </li>})}</ol></Panel>;
}

function Stage({project,m,changed,ask}:{project:Project;m:Milestone;changed:()=>Promise<void>;ask:()=>void}) {
  const base=`/projects/${project.id}/milestones/${m.id}`;
  const action=useAction();
  const [past,setPast]=useState(false);
  const closed=m.locked||!["active","completed"].includes(project.status);
  const mark=(status:string)=>action.run("Saving",async()=>{await api.put(base,{status});await changed()});
  return <div className="space-y-5">
    {m.locked&&<p className={inset+" text-sm"}>Finish first: {m.needs.filter(n=>!n.done).map(n=>n.title).join(", ")}. Mark them done yourself or submit evidence.</p>}
    {project.status==="saved"&&<p className={inset+" text-sm"}>Start the project to work on this milestone.</p>}
    <div className="text-sm"><p className="font-medium">What to show</p><ul className="mt-1.5 list-disc space-y-1 pl-5">{m.detail.requirements.map(r=><li key={r.id}>{r.text} <span className={muted}>({r.code.length?"code or snippet":"written explanation"})</span></li>)}</ul></div>
    {m.detail.tasks.length>0&&<fieldset disabled={!!action.busy} className="text-sm"><legend className="font-medium">Practice tasks you approved</legend>{m.detail.tasks.map((t,i)=><label key={i} className="mt-1 flex items-start gap-2"><input type="checkbox" className="mt-1" checked={t.done} onChange={e=>void action.run("Saving",async()=>{await api.put(`${base}/tasks/${i}`,{done:e.target.checked});await changed()})}/>{t.text}</label>)}</fieldset>}
    <ActionState {...action}/>
    {m.review&&<Result review={m.review}/>}
    {!closed&&<Submit project={project} m={m} base={base} changed={changed}/>}
    {!closed&&<label className="block border-t border-line pt-5 text-sm">Your own progress<select className={field+" sm:max-w-xs"} value={m.status} disabled={!!action.busy} onChange={e=>void mark(e.target.value)}><option value="pending">Not started</option><option value="in_progress">In progress</option><option value="completed">I finished this</option></select>
      <span className={muted}>This is only your own note. A reviewed submission is what counts as evidence.</span></label>}
    <div className="flex flex-wrap gap-2">{!closed&&<Button variant="outline" onClick={ask}>Ask the mentor about this milestone</Button>}
      {m.submissions>0&&<Button variant="outline" aria-expanded={past} onClick={()=>setPast(!past)}>{past?"Hide":"Show"} submissions ({m.submissions})</Button>}</div>
    {past&&<Past path={base.replace("/projects","")+"/submissions"} version={m.submissions}/>}
  </div>;
}

export function Result({review}:{review:Review}) {
  return <section aria-label="Review" className={inset+" space-y-3 text-sm"}>
    <div className="flex flex-wrap items-center gap-2"><p className="font-semibold">Review of submission {review.number}</p><Badge tone={tone[review.status]}>{review.label}</Badge></div>
    <ul className="space-y-2">{review.requirements?.map(r=><li key={r.id}><Badge tone={tone[r.state]}>{states[r.state]}</Badge> <strong>{r.text}</strong><br/>{r.reason}{r.evidence?.path&&` (${r.evidence.path}${lines(r.evidence)})`}{r.quote&&<blockquote className="mt-1 border-l-2 border-line pl-2">{r.quote}</blockquote>}</li>)}</ul>
    {!!review.mistakes?.length&&<div><p className="font-medium">Possible problems</p><ul className="list-disc pl-5">{review.mistakes.map((m,i)=><li key={i}>{m.note} ({m.source==="snippet"?"snippet":m.path}, line {m.line})</li>)}</ul></div>}
    {!!review.next?.length&&<div><p className="font-medium">Next steps</p><ul className="list-disc pl-5">{review.next.map(n=><li key={n}>{n}</li>)}</ul></div>}
    {review.ai&&<div><p className="font-medium">AI comment (does not change the result)</p><p>{review.ai.feedback}</p><p className="mt-1">{review.ai.hint}</p></div>}
    <Resources items={review.resources??[]}/>
    {review.method&&<p className={muted}>{review.method}</p>}
  </section>;
}

function Submit({project,m,base,changed}:{project:Project;m:Milestone;base:string;changed:()=>Promise<void>}) {
  const action=useAction();
  const [request,setRequest]=useState(()=>crypto.randomUUID());
  const [files,setFiles]=useState<{repository:number;path:string}[]>([]);
  const send=(e:FormEvent<HTMLFormElement>)=>{e.preventDefault();const form=e.currentTarget,f=new FormData(form),text=(k:string)=>String(f.get(k)??"");
    void action.run("Reviewing your submission",async()=>{
      const r=await api.post<Review>(base+"/submissions",{request,explanation:text("explanation"),documentation:text("documentation"),results:text("results"),snippet:text("snippet"),language:text("language"),files});
      form.reset();setFiles([]);setRequest(crypto.randomUUID());await changed();return `${r.label}. See the review above.`})};
  return <form onSubmit={send} className="space-y-3 text-sm"><h3 className="font-semibold">Submit your work</h3>
    <label className="block">Explain what you did, why, and what you checked<textarea name="explanation" rows={5} maxLength={8000} className={field}/></label>
    <details><summary className="cursor-pointer font-medium">Add code, documentation or results</summary><div className="mt-2 space-y-3">
      <label className="block">Code snippet<textarea name="snippet" rows={6} maxLength={20000} spellCheck={false} className={field+" font-mono"}/></label>
      <label className="block">Snippet language<select name="language" className={field+" sm:max-w-xs"}><option value="python">Python</option><option value="javascript">JavaScript</option><option value="typescript">TypeScript</option><option value="java">Java</option><option value="sql">SQL</option></select></label>
      <label className="block">Documentation or decision notes<textarea name="documentation" rows={3} maxLength={8000} className={field}/></label>
      <label className="block">Results and output<textarea name="results" rows={3} maxLength={4000} className={field}/></label></div></details>
    {project.repositories.length>0&&<Files repositories={project.repositories} chosen={files} set={setFiles}/>}
    <p className={muted}>Do not include passwords or personal data. Code is analyzed as text and never executed.{project.ai?" AI comments are on, so your explanation, results and snippet are also sent to the AI provider.":""}</p>
    <ActionState {...action}/><Button type="submit" className={primary} disabled={!!action.busy}>Submit for review</Button>
    <span className="sr-only">Milestone {m.title}</span></form>;
}

function Files({repositories,chosen,set}:{repositories:Project["repositories"];chosen:{repository:number;path:string}[];set:(f:{repository:number;path:string}[])=>void}) {
  const {data,error,reload}=useLoad(async()=>(await Promise.all(repositories.map(async r=>{
    const a=await get<{evidence:{path:string;level:number}[]}>(`/github/repositories/${r.id}/analysis`).catch((e:Error&{status?:number})=>{if(e.status===404) return {evidence:[]};throw e});
    return [...new Set(a.evidence.filter(e=>e.level>=4).map(e=>e.path))].sort().map(path=>({repository:r.id,name:r.name,path}));
  }))).flat(),repositories.map(r=>r.id).join());
  const same=(a:{repository:number;path:string},b:{repository:number;path:string})=>a.repository===b.repository&&a.path===b.path;
  return <details><summary className="cursor-pointer font-medium">Choose repository files ({chosen.length})</summary><LoadState error={error} loading={!data&&"Loading analyzed files…"} retry={reload}/>
    {data&&(data.length?<><p className={muted+" mt-1"}>Without a choice, the whole linked repository is considered.</p><div className="mt-2 max-h-52 space-y-1 overflow-auto">{data.map(f=><label key={f.repository+f.path} className="flex items-start gap-2"><input type="checkbox" className="mt-1" checked={chosen.some(c=>same(c,f))}
      onChange={e=>set(e.target.checked?[...chosen,{repository:f.repository,path:f.path}].slice(0,20):chosen.filter(c=>!same(c,f)))}/><span>{f.path} <span className={muted}>{f.name}</span></span></label>)}</div></>:<p className={muted+" mt-1"}>Analyze the linked repository first.</p>)}</details>;
}

function Past({path,version}:{path:string;version:number}) {
  type Old={id:number;number:number;status:string;label:string;created:string;review:Review;content:{explanation:string;snippet:string;files:{path:string}[]}};
  const {data,error,reload}=useLoad(()=>get<Old[]>(path),path+version);
  return <div className="space-y-2 text-sm"><LoadState error={error} loading={!data&&"Loading submissions…"} retry={reload}/>{data?.map(s=><details key={s.id} className={inset}><summary className="cursor-pointer font-medium">Submission {s.number} · {s.label} · {day(s.created)}</summary>
    {s.content.explanation&&<p className="mt-2 whitespace-pre-wrap">{s.content.explanation}</p>}{s.content.snippet&&<pre className="mt-2 max-h-60 overflow-auto text-xs">{s.content.snippet}</pre>}{s.content.files.length>0&&<p className="mt-2">Files: {s.content.files.map(f=>f.path).join(", ")}</p>}
    <Result review={{...s.review,id:s.id,number:s.number,status:s.status,label:s.label}}/></details>)}</div>;
}
