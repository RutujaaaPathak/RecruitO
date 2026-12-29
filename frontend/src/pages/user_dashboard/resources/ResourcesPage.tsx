import {useMemo} from "react";
import {useSearchParams} from "react-router-dom";
import {Check} from "lucide-react";
import {ButtonLink,EmptyState,PageHeader,Panel,PanelHeader,Placeholder,Tag,TextLink} from "../../../components/system";
import {control,field,label} from "../../../components/system/styles";
import {cn} from "@/lib/utils";
import {api} from "../../../lib/api";
import {LoadState,useLoad} from "../learningShared";
import {inHours,long,type Goal,type Plan,type Version} from "../roadmap/types";
import {ResourceList,type Selection} from "./ResourceList";

const views=[["topics","For your roadmap"],["saved","Saved"]] as const;

/** Every topic of the current roadmap with its resources, and everything the candidate saved. */
export default function ResourcesPage() {
  const [params,setParams]=useSearchParams();
  const view=params.get("view")==="saved"?"saved":"topics", wanted=Number(params.get("goal"))||undefined;
  const goals=useLoad(()=>api.get<Goal[]>("/career/goals"),"goals");
  const open=goals.data?.filter(g=>!g.archived)??[];
  const goal=open.find(g=>g.id===wanted)??open[0];
  const change=(values:Record<string,string|undefined>)=>setParams(old=>{const next=new URLSearchParams(old);
    for(const [k,v] of Object.entries(values)) if(v) next.set(k,v);else next.delete(k);
    return next});
  return <div className="max-w-5xl space-y-6 text-ink [overflow-wrap:anywhere]">
    <PageHeader title="Learning Resources" text="Videos, reading and exercises for each skill in your roadmap, chosen to fit your level and time.">
      {view==="topics"&&open.length>1&&<select aria-label="Career goal" className={cn(control,"max-w-full")} value={goal?.id} onChange={e=>change({goal:e.target.value,topic:undefined})}>
        {open.map(g=><option key={g.id} value={g.id}>{g.role}, by {long(g.target)}</option>)}</select>}
    </PageHeader>
    <nav aria-label="Learning resource sections" className="flex gap-5 overflow-x-auto border-b border-line">{views.map(([id,name])=><button key={id} type="button" aria-current={view===id?"page":undefined} onClick={()=>change({view:id==="saved"?id:undefined})}
      className={cn("rc-focus -mb-px min-h-11 shrink-0 whitespace-nowrap rounded-t border-b-2 px-0.5 text-sm font-medium transition-colors",view===id?"border-brand text-ink":"border-transparent text-soft hover:text-ink")}>{name}</button>)}</nav>
    {view==="saved"?<Panel aria-labelledby="saved"><PanelHeader id="saved" title="Saved resources"/><ResourceList path="" selection="saved"/></Panel>:<>
      <LoadState error={goals.error} loading={false} retry={goals.reload}/>
      {!goals.data&&!goals.error&&<Placeholder className="h-96"/>}
      {goals.data&&!goal&&<EmptyState title="Set a career goal first"><p>Then you get resources for the skills that job needs.</p><ButtonLink tone="primary" className="mt-5" to="/dashboard/career-roadmap">Open Career Roadmap</ButtonLink></EmptyState>}
      {goal&&<Topics key={goal.id} goal={goal} topic={params.get("topic")} pick={topic=>change({topic})}/>}</>}
  </div>;
}

function Topics({goal,topic,pick}:{goal:Goal;topic:string|null;pick:(topic:string)=>void}) {
  const base="/career/goals/"+goal.id+"/plans";
  const {data,error,reload}=useLoad(async()=>{
    const versions=await api.get<Version[]>(base);
    return {plan:versions.length?await api.get<Plan>(base+"/"+versions[0].id):undefined};
  },base);
  const plan=data?.plan;
  const rows=(plan?.topics??[]).map(t=>{
    const total=t.tasks.reduce((n,s)=>n+s.minutes,0), done=t.tasks.filter(s=>s.status==="completed").reduce((n,s)=>n+s.minutes,0);
    return {name:t.name,total,done,all:total>0&&done===total,task:t.tasks.filter(s=>!s.carried&&s.status!=="completed").sort((a,b)=>a.day.localeCompare(b.day)||a.step-b.step)[0]};
  });
  // The same session that Career Roadmap shows as up next.
  const left=rows.filter(r=>r.task).sort((a,b)=>a.task.day.localeCompare(b.task.day));
  const next=left.find(r=>r.task.status==="in_progress")??left[0];
  const current=rows.find(r=>r.name===topic)??next??rows[0];
  const name=current?.name, task=current?.task?.id;
  const selection=useMemo<Selection|undefined>(()=>name?{topic:name,...(task?{task}:{})}:undefined,[name,task]);
  if(error||!data) return <><LoadState error={error} loading={false} retry={reload}/>{!error&&<Placeholder className="h-96"/>}</>;
  if(!plan||!current||!selection) return <EmptyState title="Your roadmap is not ready yet"><p>Generate it once, and every skill in it gets its own resources here.</p><ButtonLink tone="primary" className="mt-5" to={"/dashboard/career-roadmap?goal="+goal.id}>Open Career Roadmap</ButtonLink></EmptyState>;
  return <div className="grid items-start gap-6 lg:grid-cols-[260px_minmax(0,1fr)]">
    <div className="lg:hidden"><label className={label} htmlFor="topic">Skill</label><select id="topic" className={field} value={current.name} onChange={e=>pick(e.target.value)}>
      {rows.map((r,i)=><option key={r.name} value={r.name}>{i+1}. {r.name}{r.all?" (done)":r===next?" (up next)":""}</option>)}</select></div>
    <Panel aria-labelledby="skills" className="max-lg:hidden"><PanelHeader id="skills" title={"Skills for "+goal.role}/>
      <ol className="px-3 pb-3 pt-1">{rows.map((r,i)=><li key={r.name}><button type="button" aria-current={r===current?"true":undefined} onClick={()=>pick(r.name)}
        className={cn("rc-focus flex w-full gap-3 rounded-lg px-2 py-2 text-left transition-colors",r===current?"bg-brand-tint":"hover:bg-sunken")}>
        <span aria-hidden className={cn("mt-px grid size-6 shrink-0 place-items-center rounded-full border-2 text-[11px] font-semibold tabular-nums",r.all?"border-good bg-good text-surface":r===current?"border-brand bg-brand text-on-brand":"border-line-strong text-soft")}>{r.all?<Check size={13} strokeWidth={3}/>:i+1}</span>
        <span className="min-w-0"><span className="block text-sm font-medium">{r.name}</span><span className="block text-xs text-soft">{r.all?"Done":r.done>0?`${inHours(r.done)} of ${inHours(r.total)} done`:inHours(r.total)}{r===next&&" · Up next"}</span></span></button></li>)}</ol></Panel>
    <Panel aria-labelledby="topic-title">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-5 pt-5"><div className="flex flex-wrap items-center gap-2"><h2 id="topic-title" className="text-xl font-semibold tracking-[-0.015em]">{current.name}</h2>{current===next&&<Tag tone="brand">Up next</Tag>}{current.all&&<Tag tone="good">Done</Tag>}</div>
        <TextLink to={"/dashboard/career-roadmap?goal="+goal.id}>Open in Career Roadmap</TextLink></div>
      <ResourceList key={current.name} path={base+"/"+plan.id} selection={selection}/>
    </Panel>
  </div>;
}
