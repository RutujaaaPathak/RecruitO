import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { Archive, Pencil, Plus } from "lucide-react";
import { Link } from "react-router-dom";
import { Notice, PageHeader, Panel, Placeholder, Progress, Tag } from "../../components/system";
import { button, control } from "../../components/system/styles";
import { cn } from "@/lib/utils";
import { api } from "../../lib/api";
import { parseApiDate } from "../../lib/datetime";
import { LearningResources, type Selection } from "./LearningResources";
import { AdaptivePractice } from "./AdaptivePractice";
import { LearningOverview } from "./LearningOverview";
import { RevisionCenter } from "./RevisionCenter";
import { RoadmapChanges } from "./RoadmapChanges";
import { TodayPlan } from "./TodayPlan";
import { muted, share, type PracticeRequest, type Tab } from "./learningShared";
import { GoalForm } from "./roadmap/GoalForm";
import { Schedule } from "./roadmap/Schedule";
import { Skills } from "./roadmap/Skills";
import { count, daysBetween, inHours, long, type Analysis, type Catalog, type Goal, type Plan, type Profile, type Settings, type Version } from "./roadmap/types";

const LearningAnalytics=lazy(()=>import("./LearningAnalytics"));
const tabs:[Tab,string][]=[["overview","Overview"],["roadmap","My Roadmap"],["today","Today's Plan"],["practice","Adaptive Practice"],["revision","Revision Center"],["analytics","Learning Analytics"]];
const savedTab=()=>tabs.find(([t])=>t===new URLSearchParams(window.location.search).get("view"))?.[0]??"roadmap";

/** Keep the open goal and section in the address, so a refresh returns to them. */
function remember(key:string,value:string) {
  const url=new URL(window.location.href);
  url.searchParams.set(key,value);
  window.history.replaceState(window.history.state,"",url);
}

/** How the planned finish compares with the target date. */
function margin(finish:string,target:string) {
  const n=daysBetween(finish,target);
  return n===0?"On your target date":n>0?`${count(n,"day")} before your target`:`${count(-n,"day")} after your target`;
}

export default function CareerRoadmap() {
  const [catalog,setCatalog]=useState<Catalog>();
  const [profile,setProfile]=useState<Profile>();
  const [goals,setGoals]=useState<Goal[]>([]);
  const [selected,select]=useState<number>();
  const [form,setForm]=useState<"new"|"edit">();
  const [analysis,setAnalysis]=useState<Analysis>();
  const [versions,setVersions]=useState<Version[]>([]);
  const [plan,setPlan]=useState<Plan>();
  const [busy,setBusy]=useState("");
  const [error,setError]=useState("");
  const [tab,setTab]=useState<Tab>(savedTab);
  const [practice,setPractice]=useState<PracticeRequest>();
  const [library,setLibrary]=useState<Selection>();
  const [quizzes,setQuizzes]=useState(0);
  const active=goals.find(g=>g.id===selected);
  const base="/career/goals";
  const path=base+"/"+selected;
  const current=versions[0];
  function go(next:Tab,request?:PracticeRequest) {
    setTab(next);setPractice(request);
    remember("view",next);
  }
  async function run(label:string,fn:()=>Promise<void>) {
    setError("");setBusy(label);
    try {await fn()} catch(e) {setError(e instanceof Error?e.message:"Request failed")}
    finally {setBusy("")}
  }
  async function open(g:Goal) {
    const url=base+"/"+g.id;
    const history=await api.get<Version[]>(url+"/plans");
    const next=history.length ? await api.get<Plan>(url+"/plans/"+history[0].id):undefined;
    const fresh=!next || next.revision!==g.revision ? await api.get<Analysis>(url+"/analysis"):undefined;
    remember("goal",String(g.id));
    select(g.id);setVersions(history);setPlan(next);setAnalysis(fresh);setForm(undefined);
  }
  async function load(id?:number) {
    const [roles,people,all]=await Promise.all([api.get<Catalog>("/career/roles"),api.get<Profile>("/career/profile"),api.get<Goal[]>(base)]);
    setCatalog(roles);setProfile(people);setGoals(all);
    const goal=all.find(g=>g.id===id)??all.find(g=>!g.archived)??all[0];
    if(goal) await open(goal);
  }
  useEffect(()=>{void run("Loading career goals",async()=>{
    // Revision and daily plans follow the local calendar. Without a zone the server uses UTC.
    await api.put("/career/learning/timezone",{timezone:Intl.DateTimeFormat().resolvedOptions().timeZone}).catch(()=>undefined);
    await load(Number(new URLSearchParams(window.location.search).get("goal")));
  })},[]);
  function save(s:Settings) {
    void run("Saving your goal",async()=>{
      const result=active && form==="edit"? await api.put<{id:number}>(path,{...s,revision:active.revision}):await api.post<{id:number}>(base,s);
      setForm(undefined);
      await load(result.id);
    });
  }
  function generate() {
    if(!active || (current && !window.confirm("Create a new version of this roadmap? Finished time is kept for topics that stay in the plan. You can still read the old version."))) return;
    void run("Building your schedule and coaching notes",async()=>{
      await api.post(path+"/plans",{revision:active.revision,previous:current?.id});
      await open(active);
    });
  }
  /** Shows the change at once, then saves it. Only the reply to the latest change is used. */
  const change=useRef(0), queue=useRef<Promise<unknown>>(Promise.resolve());
  function update(id:number,status:string) {
    if(!plan) return;
    const url=path+"/plans/"+plan.id, mine=++change.current;
    const show=(next:Plan)=>setPlan(now=>mine===change.current && now?.id===next.id?next:now);
    setError("");
    setPlan({...plan,topics:plan.topics.map(t=>({...t,tasks:t.tasks.map(s=>s.id===id?{...s,status}:s)}))});
    queue.current=queue.current.then(async()=>{
      try {await api.patch(url+"/tasks/"+id,{status})}
      catch(e) {setError("The session was not saved. "+(e instanceof Error?e.message:"Request failed"))}
      if(mine===change.current) await api.get<Plan>(url).then(show).catch(()=>setError("Your progress could not be refreshed."));
    });
  }
  const section:Tab=active && !active.archived && current?tab:"roadmap";
  async function refreshPlan() {
    // Today's Plan already saved the change. This only refreshes the copy behind My Roadmap.
    if(current) await api.get<Plan>(path+"/plans/"+current.id).then(setPlan).catch(()=>undefined);
  }
  const old=!!plan && (!!active?.archived || plan.id!==current?.id);
  return <div className="max-w-5xl space-y-6 text-ink [overflow-wrap:anywhere]">
    <PageHeader title="Career Roadmap" text="A study plan for the job you want, built from the skills you already have.">
      {!form && goals.length>0 && <>
        {goals.length>1 && <select className={cn(control,"max-w-full")} disabled={!!busy} aria-label="Career goal" value={selected??""} onChange={e=>{
          const next=goals.find(g=>g.id===+e.target.value);
          if(next) void run("Opening goal",()=>open(next));
        }}>{goals.map(g=><option key={g.id} value={g.id}>{g.role}, by {long(g.target)}{g.archived?" (archived)":""}</option>)}</select>}
        <button type="button" className={button.secondary} disabled={!!busy} onClick={()=>setForm("new")}><Plus size={16} aria-hidden/>New goal</button>
      </>}
    </PageHeader>
    {busy && <p role="status" className="fixed bottom-6 left-1/2 z-50 -translate-x-1/2 rounded-lg bg-brand px-4 py-2.5 text-sm font-medium text-on-brand shadow-panel">{busy}…</p>}
    {error && <Notice tone="bad">{error} <button type="button" className="rc-focus rounded font-medium underline underline-offset-4" onClick={()=>run("Refreshing",()=>load(selected))}>Refresh</button></Notice>}
    {!catalog && !error && <><Placeholder className="h-52"/><Placeholder className="h-96"/></>}
    <fieldset className="min-w-0 space-y-6" disabled={!!busy}>
      {catalog && profile && form ? <GoalForm key={form} initial={form==="edit"?active:undefined} catalog={catalog} detected={profile} save={save} cancel={()=>setForm(undefined)}/> :
      catalog && <>
        {!goals.length && <Panel className="px-5 py-12 text-center"><p className="text-lg font-medium">Set your first career goal</p>
          <p className="mx-auto mb-5 mt-1.5 max-w-[52ch] text-sm text-soft">Choose the job you want and how much time you have. RecruitO compares it with your skills and gives you a week by week plan. You do not need a resume.</p>
          <button type="button" className={button.primary} onClick={()=>setForm("new")}><Plus size={16} aria-hidden/>New goal</button></Panel>}
        {active && <>
          <Panel aria-labelledby="goal">
            <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3 px-5 pt-5">
              <div className="min-w-0"><div className="flex flex-wrap items-center gap-2"><h2 id="goal" className="text-xl font-semibold tracking-[-0.015em]">{active.role}</h2>{active.archived && <Tag>Archived</Tag>}</div>
                <p className="mt-1 text-[15px] text-soft">{active.objective}</p></div>
              {!active.archived && <div className="flex gap-2">
                <button type="button" className={button.secondary} onClick={()=>setForm("edit")}><Pencil size={15} aria-hidden/>Edit</button>
                <button type="button" className={button.secondary} onClick={()=>{
                  if(window.confirm("Archive this goal? You can still read its plans, but not change them."))
                    void run("Archiving",async()=>{await api.post(path+"/archive");await load()});
                }}><Archive size={15} aria-hidden/>Archive</button></div>}
            </div>
            {plan && <div className="space-y-2 px-5 pt-5">
              <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1 text-sm"><p className="font-semibold">{share(plan.progress.percent,plan.progress.completed)} of the plan done</p>
                <p className="text-soft"><span>{inHours(plan.progress.completed)} completed</span><span> of {inHours(plan.topics.reduce((n,t)=>n+t.tasks.reduce((m,s)=>m+s.minutes,0),0))}</span></p></div>
              <Progress value={plan.progress.percent} label="Plan done"/>
              <p className="text-xs text-faint">Counts the study time you marked as done. It does not measure how well you know a skill.</p></div>}
            <dl className="grid gap-x-8 gap-y-4 px-5 py-5 text-sm sm:grid-cols-3">
              <div><dt className="text-faint">Target date</dt><dd className="mt-1 font-medium">{long(active.target)}</dd></div>
              {plan && <div><dt className="text-faint">Planned finish</dt><dd className="mt-1 font-medium">{long(plan.timing.finish)}</dd><dd className={cn("mt-0.5 text-xs",plan.timing.finish>plan.goal.target?"text-warn":"text-soft")}>{margin(plan.timing.finish,plan.goal.target)}</dd></div>}
              <div><dt className="text-faint">Study time</dt><dd className="mt-1 font-medium">{active.hours} h a day, {count(active.days,"day")} a week</dd><dd className="mt-0.5 text-xs text-soft">{active.level}</dd></div>
            </dl>
            {current ? <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-line px-5 py-3 text-sm">
              <p className="text-soft">Roadmap · Version {plan?.version??current.version}</p>
              {versions.length>1 && <select className={control} aria-label="Roadmap history" value={plan?.id} onChange={e=>{
                const id=e.target.value;
                go("roadmap");
                void run("Opening version",async()=>setPlan(await api.get<Plan>(path+"/plans/"+id)));
              }}>{versions.map(v=><option key={v.id} value={v.id}>Version {v.version}, {parseApiDate(v.created)?.toLocaleDateString(undefined,{day:"numeric",month:"short",year:"numeric"})}</option>)}</select>}
              <div className="flex flex-wrap gap-x-5 gap-y-2 sm:ml-auto"><button type="button" className={button.text} onClick={()=>setLibrary("saved")}>Saved resources</button>
                {!active.archived && <button type="button" className={button.text} onClick={generate}>Regenerate roadmap</button>}</div>
            </div> : !active.archived && <div className="flex flex-wrap items-center gap-x-4 gap-y-3 border-t border-line px-5 py-4">
              <button type="button" className={button.primary} onClick={generate}>Generate roadmap</button><p className="text-sm text-soft">Check the skills below first. Edit the goal if something is wrong.</p></div>}
          </Panel>
          {analysis && current && !active.archived && <Notice tone="warn">You changed this goal, but the plan still uses the old settings. Choose Regenerate roadmap to update it.</Notice>}
          {current && !active.archived && <nav aria-label="Career roadmap sections" className="flex gap-5 overflow-x-auto border-b border-line">
            {tabs.map(([id,label])=><button key={id} type="button" aria-current={section===id?"page":undefined} onClick={()=>go(id)}
              className={cn("rc-focus -mb-px min-h-11 shrink-0 whitespace-nowrap rounded-t border-b-2 px-0.5 text-sm font-medium transition-colors",section===id?"border-brand text-ink":"border-transparent text-soft hover:text-ink")}>{label}</button>)}
          </nav>}
          {section==="roadmap" && <>
            {old && <Notice><strong className="font-semibold">Read-only history</strong><p className="mt-1">{active.archived?"This goal is archived, so its plan cannot be changed.":"This is an earlier version. Choose the newest version to record progress."}</p></Notice>}
            {analysis && <Skills data={analysis}/>}
            {plan && <Schedule gid={active.id} key={plan.id} plan={plan} readOnly={old} update={update} graded={()=>setQuizzes(n=>n+1)}>
              {!old && <RoadmapChanges path={path} version={`${plan.id}-${active.revision}-${plan.progress.completed}-${quizzes}`} applied={()=>void run("Opening your updated roadmap",()=>open(active))}/>}
            </Schedule>}
            {current && !active.archived && plan?.topics.some(t=>t.name==="Portfolio project") && <p className="text-sm text-soft">Your plan includes a portfolio project. <Link className="rc-focus rounded font-medium text-brand-ink underline underline-offset-4" to={"/dashboard/projects?goal="+active.id}>Choose or continue it in Projects</Link></p>}
          </>}
          {current && section==="overview" && <LearningOverview key={path} path={path} ai={active.ai} go={go} resources={setLibrary}/>}
          {current && section==="today" && <TodayPlan key={path} path={path} go={go} resources={setLibrary} changed={()=>void refreshPlan()}/>}
          {current && section==="practice" && <AdaptivePractice key={path} path={path} topics={plan?.topics.map(t=>t.name)??[]} request={practice} clear={()=>setPractice(undefined)} resources={setLibrary}/>}
          {current && section==="revision" && <RevisionCenter key={path} path={path} go={go} resources={setLibrary}/>}
          {current && section==="analytics" && <Suspense fallback={<p role="status" className={muted}>Loading analytics...</p>}><LearningAnalytics key={path} path={path} go={go}/></Suspense>}
          {library && current && <LearningResources path={path+"/plans/"+current.id} selection={library} close={()=>setLibrary(undefined)}/>}
        </>}
      </>}
    </fieldset>
  </div>;
}
