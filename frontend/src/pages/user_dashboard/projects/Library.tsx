import {useState,type FormEvent} from "react";
import {BookOpen,Check} from "lucide-react";
import {Button} from "@/components/ui/button";
import {ButtonLink,EmptyState,Panel,Tag} from "../../../components/system";
import {button,control} from "../../../components/system/styles";
import {api} from "../../../lib/api";
import {ActionState,LoadState,Meter,day,field,get,inset,muted,panel,primary,useAction,useLoad,type Spec} from "./shared";

type Goal={id:number;role:string;target:string;archived:boolean};
type Pick={id:number;key:string;title:string;level:string;hours:number;requires:string[];develops:string[];data:Spec;score:number;parts:Record<string,number>;
  lines:string[];unmet:string[];stretch:boolean;twist:string|null;project:number|null};
type Picks={batch:number|null;weights:{key:string;label:string;weight:number}[];items:Pick[]};
type LibraryData={families:{key:string;label:string}[];skills:string[];items:{key:string;title:string;family:string;level:string;hours:number;problem:string}[]};

export function Recommended({goal,open}:{goal?:number;open:(id:number)=>void}) {
  const goals=useLoad(()=>api.get<Goal[]>("/career/goals"),"goals");
  const usable=goals.data?.filter(g=>!g.archived)??[];
  const [chosen,setChosen]=useState(goal);
  const gid=usable.some(g=>g.id===chosen)?chosen:usable[0]?.id;
  return <>
    <LoadState error={goals.error} loading={!goals.data&&"Loading your career goals…"} retry={goals.reload}/>
    {goals.data&&!gid&&<EmptyState title="Create a career goal first"><p>Then projects can match your role, skills and time.</p><ButtonLink tone="primary" className="mt-5" to="/dashboard/career-roadmap">Open Career Roadmap</ButtonLink></EmptyState>}
    {gid&&<>
      {usable.length>1?<label className="flex flex-wrap items-center gap-3 text-sm text-soft">Matched to your goal<select className={control} value={gid} onChange={e=>setChosen(+e.target.value)}>{usable.map(g=><option key={g.id} value={g.id}>{g.role}, by {day(g.target)}</option>)}</select></label>
        :<p className="text-sm text-soft">Matched to your goal: <span className="font-medium text-ink">{usable[0].role}, by {day(usable[0].target)}</span></p>}
      <Picks key={gid} goal={gid} open={open}/>
    </>}
    <Custom goal={gid} open={open}/>
  </>;
}

function Picks({goal,open}:{goal:number;open:(id:number)=>void}) {
  const {data,setData,error,reload}=useLoad(()=>get<Picks>("/recommendations/"+goal),String(goal));
  const action=useAction();
  const generate=(fresh:boolean)=>action.run("Comparing projects with your profile",async()=>{setData(await api.post<Picks>("/projects/recommendations",{goal,fresh}))});
  const start=(p:Pick,now:boolean)=>action.run(now?"Starting project":"Saving project",async()=>{
    const r=await api.post<{id:number}>("/projects/start",{catalog:p.key,goal,start:now});
    if(now) open(r.id);else {await reload();return "Saved to My projects."}
  });
  // Only a project that is not started yet can be the closest match.
  const best=data?.items.filter(p=>!p.project).sort((a,b)=>b.score-a.score)[0]?.id;
  return <>
    <LoadState error={error} loading={!data&&"Loading recommendations…"} retry={reload}/>
    <ActionState {...action}/>
    {data&&!data.items.length&&<EmptyState title="Find a project that fits you"><p>Get three projects matched to your goal, skill gaps, assessments and available time.</p><button type="button" className={button.primary+" mt-5"} disabled={!!action.busy} onClick={()=>generate(false)}>Recommend projects</button></EmptyState>}
    {data?.items.map(p=><Panel key={p.id} className={p.id===best?"border-l-4 border-l-sun":undefined}><article className="space-y-4 px-5 py-5">
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-2"><div className="min-w-0 flex-1 basis-72">
          <div className="flex flex-wrap items-center gap-2"><h2 className="text-lg font-semibold tracking-[-0.01em]">{p.title}</h2>{p.id===best&&<Tag tone="brand">Closest match</Tag>}{p.project&&<Tag>In My projects</Tag>}{p.stretch&&<Tag tone="warn">Stretch</Tag>}</div>
          <p className="mt-0.5 text-sm text-soft">{p.level} · about {p.hours} hours</p></div>
        <p className="text-sm text-soft"><span className="text-lg font-semibold tabular-nums text-ink">{Math.round(100*p.score)}</span> of 100 match</p></div>
      <p className="max-w-[72ch] text-[15px]">{p.data.problem}</p>
      <div className="text-sm"><p className="font-medium">Why it fits</p><ul className="mt-1.5 max-w-[80ch] space-y-1.5">{p.lines.map(l=>{const first=l.startsWith("Learn ");return <li key={l} className="flex gap-2 text-soft">{first?<BookOpen size={16} aria-hidden className="mt-0.5 shrink-0 text-warn"/>:<Check size={16} aria-hidden className="mt-0.5 shrink-0 text-good"/>}<span>{l}</span></li>})}</ul></div>
      {p.twist&&<p className={inset+" text-sm"}><strong>An angle to consider (AI):</strong> {p.twist}</p>}
      <div className="space-y-2.5"><Details spec={{...p.data,requires:p.requires,develops:p.develops}}/>
        <details className="text-sm"><summary className="rc-focus w-fit cursor-pointer rounded font-medium text-brand-ink">Match score and how it is calculated</summary>
          <div className="mt-3 grid gap-x-8 gap-y-3 sm:grid-cols-2">{data.weights.map(w=><div key={w.key}><p className="mb-1.5 flex justify-between gap-3"><span>{w.label} <span className="text-faint">counts {Math.round(100*w.weight)}%</span></span><span className="tabular-nums">{Math.round(100*p.parts[w.key])}%</span></p><Meter label={w.label} value={p.parts[w.key]}/></div>)}</div>
          <p className={muted+" mt-3"}>The match ranks projects for you. It does not predict success.</p></details></div>
      <div className="flex flex-wrap gap-2">{p.project?<button type="button" className={button.secondary} onClick={()=>open(p.project!)}>Open project</button>:<>
        <button type="button" className={p.id===best?button.primary:button.secondary} disabled={!!action.busy} onClick={()=>start(p,true)}>Start project</button><button type="button" className={button.secondary} disabled={!!action.busy} onClick={()=>start(p,false)}>Save for later</button></>}</div>
    </article></Panel>)}
    {!!data?.items.length&&<button type="button" className={button.secondary} disabled={!!action.busy} onClick={()=>generate(true)}>Show alternatives</button>}
  </>;
}

/** Everything a candidate needs to know before and while building. */
export function Facts({spec}:{spec:Spec}) {
  const list=(title:string,items:string[])=>items.length>0&&<div><p className="font-medium">{title}</p><ul className="mt-1.5 list-disc space-y-1 pl-5 text-soft marker:text-faint">{items.map(i=><li key={i}>{i}</li>)}</ul></div>;
  const tags=(title:string,items:string[])=>items.length>0&&<div><p className="font-medium">{title}</p><p className="mt-1.5 flex flex-wrap gap-1.5">{items.map(i=><Tag key={i}>{i}</Tag>)}</p></div>;
  const text=(title:string,value:string|null)=>value&&<div className="sm:col-span-2"><p className="font-medium">{title}</p><p className="mt-1 max-w-[72ch] text-soft">{value}</p></div>;
  return <div className="grid gap-x-8 gap-y-5 text-sm sm:grid-cols-2">
    {text("Real-world use",spec.use)}
    {tags("Know this first",spec.requires)}{tags("Skills you develop",spec.develops)}{tags("Suggested stack",spec.stack)}{tags("You could also use",spec.alternatives)}
    {list("What it must do",spec.functional)}{list("How it must be built",spec.technical)}{spec.deliverables&&list("What you hand in",spec.deliverables)}{list("If you want to go further",spec.extensions)}
    {text("Architecture",spec.architecture)}
    {spec.datasets.length>0&&<div className="sm:col-span-2"><p className="font-medium">Data sources</p><ul className="mt-1.5 list-disc space-y-1 pl-5">{spec.datasets.map(d=><li key={d.url}><a className="underline" href={d.url} target="_blank" rel="noreferrer">{d.name}</a></li>)}</ul></div>}
    {text("What to talk about in an interview",spec.interview)}
  </div>;
}
function Details({spec}:{spec:Spec}) {
  return <details className="text-sm"><summary className="rc-focus w-fit cursor-pointer rounded font-medium text-brand-ink">Project details</summary><div className="mt-3"><Facts spec={spec}/></div></details>;
}

function Custom({goal,open}:{goal?:number;open:(id:number)=>void}) {
  const [shown,setShown]=useState(false);
  const library=useLoad(()=>shown?get<LibraryData>("/library"):Promise.resolve(undefined),String(shown));
  const [skills,setSkills]=useState<string[]>([]);
  const action=useAction();
  const split=(v:FormDataEntryValue|null)=>String(v??"").split(/\n|,/).map(s=>s.trim()).filter(Boolean);
  const save=(e:FormEvent<HTMLFormElement>)=>{e.preventDefault();const f=new FormData(e.currentTarget);
    void action.run("Creating project",async()=>{const r=await api.post<{id:number}>("/projects/custom",{title:f.get("title"),problem:f.get("problem"),family:f.get("family"),level:f.get("level"),
      hours:Number(f.get("hours")),skills,stack:split(f.get("stack")),functional:String(f.get("functional")??"").split("\n").map(s=>s.trim()).filter(s=>s.length>2),goal:goal??null});open(r.id)})};
  return <section className={panel+" space-y-3"}><div className="flex flex-wrap items-center justify-between gap-2"><div><h2 className="text-[15px] font-semibold tracking-normal">Your own idea</h2><p className="mt-0.5 text-sm text-soft">Describe it, and RecruitO sets up the milestones.</p></div><Button variant="outline" aria-expanded={shown} onClick={()=>setShown(!shown)}>{shown?"Close":"Create custom project"}</Button></div>
    {shown&&<LoadState error={library.error} loading={!library.data&&"Loading options…"} retry={library.reload}/>}
    {shown&&library.data&&<form onSubmit={save} className="grid gap-3 text-sm sm:grid-cols-2">
      <label className="sm:col-span-2">Title<input name="title" required minLength={3} maxLength={120} className={field}/></label>
      <label className="sm:col-span-2">Problem it solves<textarea name="problem" required minLength={20} maxLength={2000} rows={3} className={field}/></label>
      <label>Project type<select name="family" className={field}>{library.data.families.map(f=><option key={f.key} value={f.key}>{f.label}</option>)}</select></label>
      <label>Level<select name="level" className={field}>{["Beginner","Intermediate","Advanced"].map(l=><option key={l}>{l}</option>)}</select></label>
      <label>Estimated hours<input name="hours" type="number" required min={2} max={500} defaultValue={30} className={field}/></label>
      <label>Technology stack, separated by commas<input name="stack" className={field}/></label>
      <label className="sm:col-span-2">Requirements, one per line<textarea name="functional" rows={3} className={field}/></label>
      <label className="sm:col-span-2">Add a skill you want to develop<select className={field} value="" onChange={e=>{if(e.target.value) setSkills(s=>[...new Set([...s,e.target.value])].slice(0,12))}}><option value="">Choose…</option>{library.data.skills.map(s=><option key={s}>{s}</option>)}</select></label>
      {skills.length>0&&<div className="flex flex-wrap gap-2 sm:col-span-2">{skills.map(s=><button type="button" key={s} aria-label={"Remove "+s} onClick={()=>setSkills(skills.filter(x=>x!==s))} className="rounded-md bg-sunken px-2 py-1 text-ink">{s} ×</button>)}</div>}
      <div className="space-y-2 sm:col-span-2"><ActionState {...action}/><Button type="submit" className={primary} disabled={!!action.busy}>Create project</Button></div>
    </form>}
  </section>;
}
