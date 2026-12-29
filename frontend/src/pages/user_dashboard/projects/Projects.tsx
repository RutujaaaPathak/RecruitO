import {useSearchParams} from "react-router-dom";
import {Archive,Check} from "lucide-react";
import {BackButton,EmptyState,PageHeader,Panel,PanelHeader,Progress as Bar,Tabs,Tag,TextLink,type Tone} from "../../../components/system";
import {button} from "../../../components/system/styles";
import {cn} from "@/lib/utils";
import {api} from "../../../lib/api";
import {Github} from "./Github";
import {Facts,Recommended} from "./Library";
import {Mentor} from "./Mentor";
import {Milestones} from "./Milestones";
import {EvaluationView,PortfolioView} from "./Reports";
import {Skills} from "./Skills";
import {Viva} from "./Viva";
import {ActionState,LoadState,day,get,statusNames,upNext,useAction,useLoad,type Progress,type Project} from "./shared";

type Card={id:number;title:string;status:Project["status"];origin:string;level:string;hours:number;family:string;updated:string;progress:Progress;next:string|null};
const views=[["mine","My projects"],["recommended","Recommended"],["github","GitHub"],["skills","Skill evidence"]] as const;
const tabs=[["roadmap","Development roadmap"],["overview","Details"],["mentor","AI Mentor"],["github","GitHub analysis"],["viva","Technical viva"],["evaluation","Evaluation"],["skills","Skill evidence"],["portfolio","Portfolio"]] as const;
const tones:Record<Project["status"],Tone>={active:"brand",saved:"neutral",completed:"good",archived:"neutral"};
const steps=[["Choose a project","Pick one that builds the skills your goal needs, or use your own idea."],["Build it step by step","Finish each milestone and submit your work. You get a review with what is still missing."],["Explain it","Practise with a technical viva, then export a portfolio page for interviews."]];

export default function Projects() {
  const [params,setParams]=useSearchParams();
  const pid=Number(params.get("project"))||undefined,goal=Number(params.get("goal"))||undefined;
  const list=useLoad(()=>get<Card[]>(""),"list");
  const view=params.get("view")??(goal||list.data&&!list.data.length?"recommended":"mine");
  const open=(id:number)=>{void list.reload();setParams({project:String(id)})};
  const names=(list.data??[]).filter(p=>p.status!=="archived");
  return <div className="max-w-5xl space-y-6 text-ink [overflow-wrap:anywhere]">
    {pid?<Workspace key={pid} id={pid} names={names} back={()=>{void list.reload();setParams({view:"mine"})}} params={params} go={(tab,milestone)=>setParams({project:String(pid),tab,...(milestone?{milestone:String(milestone)}:{})})}/>:<>
      <PageHeader title="Projects" text="Build a project for the job you want, and collect proof of your work that you can explain in interviews."/>
      <Tabs label="Project sections" items={views} active={view} go={v=>setParams({view:v})}/>
      <LoadState error={list.error} loading={!list.data&&"Loading projects…"} retry={list.reload}/>
      {list.data&&view==="recommended"&&<Recommended goal={goal} open={open}/>}{list.data&&view==="mine"&&<Mine items={list.data} open={open} find={()=>setParams({view:"recommended"})}/>}
      {list.data&&view==="github"&&<Github projects={names}/>}{list.data&&view==="skills"&&<Skills/>}</>}
  </div>;
}

/** Reviewed work and self-reported work are never added together. */
function Counts({p}:{p:Progress}) {
  return <p className="flex flex-wrap gap-x-5 gap-y-1 text-sm"><span>Evidence shown: {p.shown} of {p.milestones} milestones</span><span className="text-soft">Marked done by you: {p.marked} of {p.milestones}</span></p>;
}

function Mine({items,open,find}:{items:Card[];open:(id:number)=>void;find:()=>void}) {
  const started=items.some(p=>p.progress.shown>0), first=items.find(p=>p.status==="active")?.id;
  return <>
    {!items.length&&<EmptyState title="You have no projects yet"><p>RecruitO can suggest three that fit your career goal, skills and time.</p><button type="button" className={button.primary+" mt-5"} onClick={find}>Find a project</button></EmptyState>}
    {(["active","saved","completed","archived"] as const).map(s=>{const rows=items.filter(p=>p.status===s);return rows.length>0&&<Panel key={s} aria-label={statusNames[s]+" projects"}>
      <PanelHeader title={`${statusNames[s]} (${rows.length})`}/>
      <div className="mt-2 divide-y divide-line border-t border-line">{rows.map(p=><article key={p.id} className="grid items-center gap-x-8 gap-y-4 px-5 py-5 sm:grid-cols-[minmax(0,1fr)_auto]">
        <div className="min-w-0 space-y-3"><div><h3 className="text-lg font-semibold tracking-[-0.01em]">{p.title}</h3><p className="mt-0.5 text-sm text-soft">{[p.family,p.level,`about ${p.hours} hours`,...(p.origin==="custom"?["your own idea"]:[])].join(" · ")}</p></div>
          {s!=="saved"&&<div className="space-y-2"><Counts p={p.progress}/><Bar label="Milestones with evidence" value={p.progress.demonstrated}/></div>}
          <p className="text-sm text-soft">{p.next&&s==="active"&&<><span className="font-medium text-ink">Next: {p.next}</span> · </>}Updated {day(p.updated)}</p></div>
        <button type="button" className={p.id===first?button.primary:button.secondary} aria-label={(s==="active"?"Continue ":"Open ")+p.title} onClick={()=>open(p.id)}>{s==="active"?"Continue":"Open"}</button>
      </article>)}</div></Panel>})}
    {!started&&<Panel aria-labelledby="how"><PanelHeader id="how" title="How projects work"/><ol className="grid gap-x-8 gap-y-5 px-5 pb-5 pt-3 sm:grid-cols-3">{steps.map(([name,text],i)=><li key={name} className="flex gap-3 text-sm">
      <span aria-hidden className="grid size-6 shrink-0 place-items-center rounded-full bg-brand-tint text-xs font-semibold text-brand-ink">{i+1}</span><div><p className="font-medium">{name}</p><p className="mt-0.5 text-soft">{text}</p></div></li>)}</ol></Panel>}
    {!!items.length&&<button type="button" className={button.secondary} onClick={find}>Find another project</button>}
  </>;
}

/** One segment for each milestone. Pressing one opens it. */
function Track({project,open}:{project:Project;open:(id:number)=>void}) {
  const next=upNext(project);
  return <ol aria-label="Milestones" className="flex gap-1.5">{project.milestones.map((m,i)=>{
    const state=m.demonstrated?"evidence shown":m.reported?"marked done by you":m.id===next?.id?"next":m.locked?"locked":"open";
    return <li key={m.id} className="min-w-0 flex-1"><button type="button" title={`${m.title}: ${state}`} aria-label={`Milestone ${i+1}, ${m.title}, ${state}`} onClick={()=>open(m.id)} className="rc-focus group block w-full rounded py-2 text-left">
      <span className={cn("block h-2 rounded-full transition-colors",m.demonstrated?"bg-good":m.reported?"bg-info":m.id===next?.id?"bg-sun":"bg-sunken group-hover:bg-line-strong")}/>
      <span aria-hidden className={cn("mt-1.5 hidden items-center gap-1 truncate text-xs sm:flex",m.id===next?.id?"font-medium text-ink":"text-soft")}>{m.demonstrated&&<Check size={12} className="shrink-0 text-good"/>}<span className="truncate">{m.title}</span></span></button></li>})}</ol>;
}

function Workspace({id,names,back,params,go}:{id:number;names:{id:number;title:string}[];back:()=>void;params:URLSearchParams;go:(tab:string,milestone?:number)=>void}) {
  const {data,error,reload}=useLoad(()=>get<Project>("/"+id),String(id));
  const action=useAction();
  // A saved project is still being considered, so it opens on its details.
  const tab=params.get("tab")??(data?.status==="saved"?"overview":"roadmap"),milestone=Number(params.get("milestone"))||undefined;
  const status=(status:string,ask?:string)=>{if(!ask||window.confirm(ask)) void action.run("Saving",async()=>{await api.put(`/projects/${id}/status`,{status});await reload()})};
  const next=data&&upNext(data);
  return <><BackButton onClick={back}>All projects</BackButton><LoadState error={error} loading={!data&&"Opening project…"} retry={reload}/>
    {data&&<><PageHeader title={data.title} text={data.spec.problem}>
        {data.status==="saved"&&<button type="button" className={button.primary} disabled={!!action.busy} onClick={()=>status("active")}>Start project</button>}
        {data.status==="active"&&<button type="button" className={button.secondary} disabled={!!action.busy} onClick={()=>status("completed",data.progress.shown<data.progress.milestones?`Only ${data.progress.shown} of ${data.progress.milestones} milestones have evidence. Mark the project as completed anyway?`:undefined)}>Mark project completed</button>}
        {(data.status==="completed"||data.status==="archived")&&<button type="button" className={button.secondary} disabled={!!action.busy} onClick={()=>status("active")}>Continue project</button>}
        {data.status!=="archived"&&<button type="button" className={button.secondary} disabled={!!action.busy} onClick={()=>status("archived","Archive this project? It becomes read-only and you can restore it later.")}><Archive size={15} aria-hidden/>Archive</button>}
      </PageHeader>
      <Panel aria-label="Progress" className="space-y-3 px-5 py-4">
        <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2"><div className="flex flex-wrap items-center gap-3 text-sm"><Tag tone={tones[data.status]}>{statusNames[data.status]}</Tag><span className="text-soft">{data.family} · {data.spec.level} · about {data.spec.hours} hours</span></div><Counts p={data.progress}/></div>
        <Track project={data} open={m=>go("roadmap",m)}/>
        {next&&data.status==="active"&&<p className="text-sm text-soft">Next: <button type="button" className={button.text} onClick={()=>go("roadmap",next.id)}>{next.title}</button></p>}
        <ActionState {...action}/></Panel>
      <Tabs label="Project workspace" items={tabs} active={tab} go={t=>go(t)}/>
      {tab==="overview"&&<><Panel aria-label="Project details" className="px-5 py-5"><Facts spec={data.spec}/></Panel>{data.roadmap&&<p className="text-sm text-soft">This project can fill the Portfolio project milestone in your <TextLink to="/dashboard/career-roadmap">Career Roadmap</TextLink>. Record the time you spend there yourself.</p>}</>}
      {tab==="roadmap"&&<Milestones key={milestone} project={data} focus={milestone} changed={reload} ask={m=>go("mentor",m)}/>}
      {tab==="mentor"&&<Mentor project={data} milestone={milestone} go={go} changed={reload}/>}
      {tab==="github"&&<Github project={id} projects={names} changed={reload}/>}{tab==="viva"&&<Viva project={data} go={go}/>}{tab==="evaluation"&&<EvaluationView project={data}/>}
      {tab==="skills"&&<Skills project={id}/>}{tab==="portfolio"&&<PortfolioView project={data}/>}</>}
  </>;
}
