import {useEffect,useRef,useState} from "react";
import {Button} from "@/components/ui/button";
import {api} from "../../../lib/api";
import {deadlineText} from "../../../lib/datetime";
import {ActionState,Badge,Cards,LoadState,get,inset,muted,plural,primary,quiet,root,tones,useAction,useFresh,useLoad,type Actions,type Rule,type Job,type State} from "./shared";

type Row={text:string;kind:string;importance:string;skills:string[];quote:string|null;state:State;reason:string;evidence:{source:string;label:string;text:string}[]};
type Step={requirement:string;importance:string;state:State;skill:string;topic:string|null;projects:{key:string;title:string}[];steps:string[]};
type Detail=Job&{description:string;requirements:Row[];eligibility:{status:string;checks:Rule[]};preferences:{name:string;fits:boolean|null}[];parts:{key:string;label:string;weight:number;value:number|null;counted:number;points:number}[];factor:number;
  projects:{source:string;label:string;text:string;supports:string[]}[];preparation:Step[];states:Record<State,string>;notice:string};
type Side={coverage:number|null;counts:Record<string,{total:number;shown:number;partly:number}>};
type Simulation={current:Side;hypothetical:Side;changes:{requirement:string;before:State;after:State}[];remaining:string[];projects:{key:string;title:string;hours:number;builds:string[]}[];notice:string};
const marks={ok:"Strong",unclear:"Developing",blocked:"Weak"} as const,says={ok:"Fits",unclear:"Check",blocked:"Not met"} as const;

export function Details({id,actions,close,version}:{id:number;actions:Actions;close:()=>void;version:number}) {
  const box=useRef<HTMLDialogElement>(null);
  const {data,error,reload}=useFresh(()=>get<Detail>("/jobs/"+id),"job"+id,version);
  const near=useLoad(()=>get<{jobs:Job[]}>(`/jobs/${id}/similar`),"similar"+id);
  useEffect(()=>{if(!box.current?.open) box.current?.showModal()},[]);
  const skills=data?.requirements.filter(r=>r.kind==="skill")??[],other=data?.requirements.filter(r=>r.kind!=="skill")??[];
  const rows=(list:Row[])=><ul className="space-y-2">{list.map((r,i)=><li key={i} className="rounded-lg border border-line p-3 text-sm"><div className="flex flex-wrap items-center gap-2"><span className="font-medium">{r.text}</span><Badge tone={tones[r.state]}>{data!.states[r.state]}</Badge><span className={muted}>{r.importance}</span></div><p className="mt-1">{r.reason}</p>
    {(r.evidence.length>0||r.quote)&&<details className="mt-1"><summary className="cursor-pointer">Why</summary><ul className="mt-1 space-y-1">{r.quote&&<li className={muted}>Job: “{r.quote}”</li>}{r.evidence.map((e,n)=><li key={n} className={muted}>{e.source} · {e.label}: “{e.text}”</li>)}</ul></details>}</li>)}</ul>;
  return <dialog ref={box} aria-label="Job details" onClose={close} className="m-auto max-h-[92vh] w-[min(56rem,96vw)] overflow-y-auto rounded-xl bg-surface p-5 text-ink backdrop:bg-black/60 [overflow-wrap:anywhere]"><div className="space-y-5">
    <div className="flex items-start justify-between gap-3"><div><h2 className="text-lg font-semibold">{data?.title??"Job details"}</h2>{data&&<p className={muted}>{data.company??"Company not stated"} · {data.location||"Location not stated"}</p>}</div><Button variant="outline" size="sm" className={quiet} onClick={()=>box.current?.close()}>Close</Button></div>
    <LoadState error={error} loading={!data&&!error&&"Loading the job…"} retry={reload}/>
    {data&&<><p className="text-sm">{[data.facts.mode_label,data.facts.employment_label,data.facts.pay??"Pay not stated",data.experience].filter(Boolean).join(" · ")}</p>
      {data.deadline&&<p className="text-sm">Apply by {deadlineText(data.deadline,data.closes_at,data.deadline_timezone)}</p>}
      {data.facts.notes.map(n=><p key={n} className={muted}>{n}</p>)}
      <div className="flex flex-wrap items-center gap-2">{data.applied?<Badge tone="Strong">Applied</Badge>:data.state==="open"?<Button className={primary} disabled={actions.busy} onClick={()=>{box.current?.close();actions.apply(data)}}>Apply Now</Button>:<Badge tone="Weak">{data.state==="closed"?"Closed":"Deadline passed"}</Badge>}
        <Button variant="outline" className={quiet} disabled={actions.busy} aria-pressed={data.saved} onClick={()=>actions.act(data.saved?"Removing":"Saving",()=>data.saved?api.del(`${root}/saved/${id}`):api.put(`${root}/saved/${id}`,{}))}>{data.saved?"Saved":"Save"}</Button><a className="text-sm underline" href={`/dashboard/resume?view=match&job=${id}`}>Compare my resume versions</a></div>
      <section className="space-y-2"><h3 className="font-semibold">Why this job</h3><ul className="list-disc space-y-1 pl-5 text-sm">{data.match!.why.map(w=><li key={w}>{w}</li>)}</ul>
        <details className="text-sm"><summary className="cursor-pointer font-medium">How the fit of {Math.round(100*data.match!.score)} was calculated</summary><div className="mt-2 overflow-x-auto"><table className="w-full text-left"><thead><tr><th className="pr-3">Part</th><th className="pr-3">Value</th><th className="pr-3">Weight</th><th>Points</th></tr></thead><tbody>{data.parts.map(p=><tr key={p.key} className="border-t border-line"><td className="py-1 pr-3">{p.label}</td><td className="pr-3">{p.value===null?"Unknown, counted as 35%":Math.round(100*p.value)+"%"+(p.counted<p.value-.005?`, counted as ${Math.round(100*p.counted)}% because the job is far from your field`:"")}</td><td className="pr-3">{Math.round(100*p.weight)}%</td><td>{p.points}</td></tr>)}</tbody></table></div>
          {data.factor<1&&<p className="mt-1">The total is multiplied by {data.factor} because of a stated rule below.</p>}<p className={muted+" mt-1"}>{data.notice}</p></details></section>
      <section className="space-y-2"><h3 className="font-semibold">Eligibility</h3>{data.eligibility.checks.length?<ul className="space-y-1 text-sm">{data.eligibility.checks.map(c=><li key={c.rule}><Badge tone={marks[c.status]}>{says[c.status]}</Badge> <span className="font-medium">{c.rule}:</span> {c.text}</li>)}</ul>:<p className={muted}>The listing states no rule about experience, graduation year or education.</p>}
        {data.preferences.length>0&&<p className="text-sm">Your preferences: {data.preferences.map(p=>`${p.name.toLowerCase()} ${p.fits===null?"not stated":p.fits?"fits":"does not fit"}`).join(", ")}.</p>}</section>
      <section className="space-y-2"><h3 className="font-semibold">Skill requirements</h3>{skills.length?rows(skills):<p className={muted}>The listing names no skill, so nothing can be compared.</p>}{other.length>0&&<details><summary className="cursor-pointer text-sm font-medium">Other requirements and duties ({other.length})</summary><div className="mt-2">{rows(other)}</div></details>}</section>
      {data.projects.length>0&&<section className="space-y-2"><h3 className="font-semibold">Your relevant project work</h3><ul className="space-y-2 text-sm">{data.projects.map(p=><li key={p.source+p.label} className={inset+" !p-3"}><p className="font-medium">{p.label}</p><p className={muted}>{p.text}</p><p>Supports: {[...new Set(p.supports)].join(", ")}</p></li>)}</ul></section>}
      {data.preparation.length>0&&<section className="space-y-2"><h3 className="font-semibold">How to prepare</h3><ul className="space-y-2 text-sm">{data.preparation.map(p=><li key={p.skill} className={inset+" !p-3"}><p className="font-medium">{p.requirement} <span className={muted}>({p.importance})</span></p><ol className="list-decimal pl-5">{p.steps.map(s=><li key={s}>{s}</li>)}</ol>
        <p className="mt-1 flex flex-wrap gap-x-4 gap-y-1">{p.topic&&<><a className="underline" href="/dashboard/career-roadmap">Career Roadmap and resources</a><a className="underline" href="/dashboard/career-roadmap?view=practice">Practice assessment</a></>}{p.projects.length>0&&<a className="underline" href="/dashboard/projects?view=recommended">Project library</a>}</p></li>)}</ul></section>}
      {skills.some(r=>tones[r.state]!=="Strong")&&<Simulator id={id} rows={skills} steps={data.preparation} states={data.states}/>}
      <section className="space-y-2"><h3 className="font-semibold">Description</h3><p className="whitespace-pre-wrap text-sm">{data.description||"The employer gave no description."}</p></section>
      {!!near.data?.jobs.length&&<section className="space-y-2"><h3 className="font-semibold">Similar jobs</h3><Cards jobs={near.data.jobs.slice(0,4)} actions={actions}/></section>}</>}
  </div></dialog>;
}

function Simulator({id,rows,steps,states}:{id:number;rows:Row[];steps:Step[];states:Record<State,string>}) {
  const [plan,setPlan]=useState<Record<string,"study"|"prove">>({}),[projects,setProjects]=useState<string[]>([]),[out,setOut]=useState<Simulation>();
  const action=useAction();
  const open=rows.filter(r=>tones[r.state]!=="Strong"),library=new Map(steps.flatMap(s=>s.projects.map(p=>[p.key,p.title] as const)));
  const by=(k:string)=>Object.entries(plan).filter(([,v])=>v===k).map(([s])=>s);
  const side=(label:string,s:Side)=><div className={inset}><dt className={muted}>{label}</dt><dd className="text-2xl font-semibold">{s.coverage===null?"Unknown":s.coverage+"%"}</dd><dd className={muted}>{s.counts.mandatory.shown} of {s.counts.mandatory.total} mandatory skills shown</dd></div>;
  return <section className="space-y-3 rounded-lg border border-brand p-4"><h3 className="font-semibold">What if I prepared?</h3><p className={muted}>Choose what you would do. Nothing is saved, and your skill evidence does not change.</p>
    <div className="space-y-2">{open.map(r=><label key={r.text} className="flex flex-wrap items-center justify-between gap-2 text-sm"><span>{r.text} <span className={muted}>({states[r.state]})</span></span><select aria-label={"Plan for "+r.text} className="rounded-lg border border-line-strong bg-surface p-2" value={plan[r.skills[0]]??""} onChange={e=>{const v=e.target.value;setPlan(p=>{const n={...p};if(v) n[r.skills[0]]=v as "study"|"prove";else delete n[r.skills[0]];return n})}}><option value="">No change</option><option value="study">Study it</option><option value="prove">Demonstrate it in an assessment</option></select></label>)}</div>
    {library.size>0&&<fieldset className="text-sm"><legend className="font-medium">Complete a project</legend>{[...library].map(([k,t])=><label key={k} className="flex items-center gap-2"><input type="checkbox" checked={projects.includes(k)} disabled={!projects.includes(k)&&projects.length>=5} onChange={e=>setProjects(e.target.checked?[...projects,k]:projects.filter(x=>x!==k))}/>{t}</label>)}</fieldset>}
    <Button className={primary} disabled={!!action.busy||!Object.keys(plan).length&&!projects.length} onClick={()=>void action.run("Calculating",async()=>{setOut(await api.post<Simulation>(`${root}/jobs/${id}/simulate`,{study:by("study"),prove:by("prove"),projects}))})}>Show the effect</Button><ActionState {...action}/>
    {out&&<div className="space-y-2" aria-live="polite"><dl className="grid gap-3 sm:grid-cols-2">{side("Coverage now",out.current)}{side("Hypothetical coverage",out.hypothetical)}</dl>
      {out.changes.length?<ul className="list-disc pl-5 text-sm">{out.changes.map(c=><li key={c.requirement}>{c.requirement}: {states[c.before]} → {states[c.after]}</li>)}</ul>:<p className="text-sm">This would not change the coverage of this job.</p>}
      {out.projects.map(p=><p key={p.key} className={muted}>{p.title}: about {plural(p.hours,"hour")}</p>)}{out.remaining.length>0&&<p className="text-sm">Still not shown: {out.remaining.join(", ")}.</p>}<p className={muted}>{out.notice}</p></div>}
  </section>;
}
