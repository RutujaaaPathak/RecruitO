import { lazy, Suspense, useEffect, useState, type FormEvent } from "react";
import { BookOpen, CalendarDays, CheckCircle2, Plus, Route } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Knowledge, type Focus } from "./Knowledge";
import { LearningResources, type Selection } from "./LearningResources";
import { AdaptivePractice } from "./AdaptivePractice";
import { LearningOverview } from "./LearningOverview";
import { RevisionCenter } from "./RevisionCenter";
import { RoadmapChanges } from "./RoadmapChanges";
import { TodayPlan } from "./TodayPlan";
import { field, muted, panel, primary, share, type PracticeRequest, type Tab } from "./learningShared";
import { api } from "../../lib/api";

const LearningAnalytics=lazy(()=>import("./LearningAnalytics"));
const tabs:[Tab,string][]=[["overview","Overview"],["roadmap","My Roadmap"],["today","Today's Plan"],["practice","Adaptive Practice"],["revision","Revision Center"],["analytics","Learning Analytics"]];
const savedTab=()=>tabs.find(([t])=>t===new URLSearchParams(window.location.search).get("view"))?.[0]??"roadmap";

type Settings = {
  role:string; level:string; current:string[]; excluded:string[]; technologies:string[];
  companies:string[]; target:string; hours:number; days:number; format:string;
  language:string; cost:string; objective:string; ai:boolean; advanced:boolean;
};
type Goal = Settings & {id:number; revision:number; archived:boolean};
type Catalog = {roles:string[]; skills:string[]};
type Profile = {
  resume:boolean;
  skills:Record<string,{claims:string[]; sources:string[]; status:string; suggestion:string}>;
  practice:Record<string,{count:number; average:number}>;
};
type Task = {id:number; step:number; day:string; status:string; minutes:number; activity:string; carried:boolean};
type Topic = {
  name:string; category:string; minutes:number; description:string; target:string; objective:string;
  difficulty:string; gap:string; prerequisites:string[]; demand:number; importance:number;
  reason:string; priority:number;
};
type Analysis = {goal:Settings; topics:Topic[]; optional:string[]; profile:Profile; postings:number};
type Version = {id:number; version:number; created:string; revision:number};
type Plan = Omit<Analysis,"topics"> & {
  id:number; revision:number; version:number; topics:(Topic & {tasks:Task[]})[];
  timing:{start:string; finish:string; capacity:number; total:number; shortfall:number; remaining:number};
  coach:{ai:boolean; focus:string; advice:string; relevance:string; exercise:string; objective:string; project:string};
  progress:{completed:number; percent:number};
};

const list=(s:string)=>Array.from(new Set(s.split(",").map(v=>v.trim()).filter(Boolean)));
const fmt=(d:string)=>new Date(d+"T00:00:00").toLocaleDateString(undefined,{month:"short",day:"numeric",year:"numeric"});
// The server accepts targets from the UTC day and plans on the local day, so offer the later one.
const today=()=>{const d=new Date();return [d.toISOString().slice(0,10),d.toLocaleDateString("sv")].sort()[1]};
/** Keep the open goal and section in the address, so a refresh returns to them. */
function remember(key:string,value:string) {
  const url=new URL(window.location.href);
  url.searchParams.set(key,value);
  window.history.replaceState(window.history.state,"",url);
}

function GoalForm({initial,catalog,detected,save,cancel}:{
  initial?:Goal; catalog:Catalog; detected:Profile;
  save:(s:Settings)=>void; cancel:()=>void;
}) {
  const [role,setRole]=useState(initial ? (catalog.roles.includes(initial.role)?initial.role:"Custom") : "");
  const [excluded,setExcluded]=useState(initial?.excluded ?? []);
  const [ai,setAI]=useState(initial?.ai ?? false);
  const options=(name:string,label:string,items:string[],value?:string)=>
    <label>{label}<select className={field} name={name} defaultValue={value}>{items.map(x=><option key={x}>{x}</option>)}</select></label>;
  function submit(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form=new FormData(event.currentTarget);
    const get=(k:string)=>String(form.get(k)??"").trim();
    save({role:role==="Custom"?get("custom"):role,level:get("level"),current:list(get("current")),
      technologies:list(get("technologies")),companies:list(get("companies")),target:get("target"),hours:+get("hours"),
      days:+get("days"),format:get("format"),language:get("language"),cost:get("cost"),
      objective:get("objective"),advanced:form.has("advanced"),ai,excluded});
  }
  const claims=Object.entries(detected.skills).filter(([,v])=>v.claims.length);
  return <form onSubmit={submit} className={panel+" space-y-5"}>
    <h2 className="text-xl font-semibold">{initial?"Edit career goal":"Set a career goal"}</h2>
    <div className="grid gap-4 sm:grid-cols-2 text-sm font-medium">
      <label>Target role<select className={field} value={role} required onChange={e=>setRole(e.target.value)}>
        <option value="">Choose a career</option>{catalog.roles.map(r=><option key={r}>{r}</option>)}
      </select></label>
      {role==="Custom" && <label>Custom career<input className={field} name="custom" maxLength={100} required defaultValue={initial?.role}/></label>}
      {options("level","Experience",["Beginner","Intermediate","Experienced"],initial?.level)}
      <div className="sm:col-span-2 space-y-2">
        <h3>Review detected skills</h3>
        <p className={muted}>{detected.resume?"Resume text available.":"No parsed resume yet."} Uncheck claims to exclude them from this goal. Practice evidence remains separate.</p>
        <div className="flex flex-wrap gap-2">{claims.map(([n,v])=>
          <label key={n} className="rounded-lg bg-indigo-50 p-2 dark:bg-indigo-950">
            <input type="checkbox" checked={!excluded.includes(n)} onChange={()=>setExcluded(old=>old.includes(n)?old.filter(x=>x!==n):[...old,n])}/> {n} · {v.claims.join(", ")}
          </label>)}</div>
      </div>
      <label>Current skills · comma separated<input className={field} name="current" defaultValue={initial?.current.join(", ")}/></label>
      <label>Preferred technologies · comma separated<input className={field} name="technologies" list="catalog" required={role==="Custom"} defaultValue={initial?.technologies.join(", ")}/>
        <datalist id="catalog">{catalog.skills.map(n=><option key={n}>{n}</option>)}</datalist>
        {role==="Custom" && <span className={muted}>Add the skills this role requires to build your custom path.</span>}
      </label>
      <label>Target companies · optional<input className={field} name="companies" defaultValue={initial?.companies.join(", ")}/></label>
      <label>Target date<input name="target" className={field} type="date" required min={today()} defaultValue={initial?.target}/></label>
      <label>Hours per study day<input name="hours" className={field} type="number" min=".5" max="12" step=".5" required defaultValue={initial?.hours??1}/></label>
      <label>Study days per week<input name="days" className={field} type="number" min="1" max="7" required defaultValue={initial?.days??5}/></label>
      {options("format","Learning format",["Mixed","Reading","Video","Hands-on"],initial?.format)}
      {options("cost","Learning budget",["Free","Paid","Either"],initial?.cost)}
      <label>Preferred language<input className={field} name="language" required maxLength={100} defaultValue={initial?.language??"English"}/></label>
      <label className="sm:col-span-2">Career objective<textarea name="objective" className={field} minLength={2} maxLength={500} required defaultValue={initial?.objective}/></label>
    </div>
    <label className="block text-sm"><input name="advanced" type="checkbox" defaultChecked={initial?.advanced}/> Schedule optional advanced topics</label>
    <label className="block text-sm"><input type="checkbox" checked={ai} onChange={()=>setAI(!ai)}/> Use AI for coaching, resource suggestions and practice quizzes</label>
    <p className={muted}>Optional coaching shares only public resource details, prior quiz prompts, session number, a catalogue role, topic, gap category and preset learning preferences with the configured AI provider. The learning coach and learning resources also send catalogue concept names with your computed practice figures, such as answers correct, estimates and revision dates, when you ask for an AI explanation. Your resume, companies, questions and personal text stay local.</p>
    <div className="flex flex-wrap gap-3"><Button className={primary} type="submit">Save goal</Button><Button type="button" variant="outline" onClick={cancel}>Cancel</Button></div>
  </form>;
}

function Review({data,open,test}:{data:Analysis;test?:(s:Focus)=>void;open?:(s:Selection)=>void}) {
  const {profile,topics,postings}=data;
  return <section className={panel+" space-y-4"}>
    <h2 className="font-semibold text-xl">Skills &amp; evidence</h2>
    <p className={muted}>Claims are not proof of mastery. Missing means no relevant claim or qualifying practice was found. Company assessments are excluded.</p>
    <div className="flex flex-wrap gap-2">{Object.entries(profile.skills).map(([n,v])=>
      <span className="text-sm rounded-lg bg-slate-100 dark:bg-white/5 px-3 py-2" key={n}>{n} · {v.claims.concat(v.sources).join(", ") || "No evidence"} · {v.status}</span>)}</div>
    {!Object.keys(profile.skills).length && <p>No skills recorded. Add skills by editing this goal.</p>}
    <div className="grid gap-2 sm:grid-cols-3">{Object.entries(profile.practice).map(([name,v])=>
      <div key={name} className={muted}>{name} · {v.count} scored · {v.average}% average</div>)}</div>
    {!Object.keys(profile.practice).length && <p className={muted}>No scored practice yet. You can start with the suggested foundations.</p>}
    <h3 className="font-semibold">Role requirements</h3>
    {["Missing","Verify","Improve","Demonstrated","Optional advanced"].map(g=>{
      const names=topics.filter(t=>t.gap===g).map(t=>t.name);
      return names.length?<p key={g} className="text-sm"><strong>{g}</strong> · {names.join(", ")}</p>:null;
    })}
    {!data.goal.advanced && !!data.optional.length && <p className={muted}>Optional, outside this schedule · {data.optional.join(", ")}</p>}
    <p className={muted}>{postings?postings+" matching open RecruitO postings with recognized skill tags informed this plan.":"Insufficient local postings for demand weighting. Using the curriculum and your preferences."}</p>
    <details><summary className="cursor-pointer font-medium">Explore {topics.length} scheduled topics</summary>
      {topics.map(t=><details key={t.name} className="mt-3 border-l-2 border-indigo-400 pl-3 text-sm space-y-1">
        <summary className="cursor-pointer">{t.name} · {t.gap} · {t.minutes/60} h</summary>
        <p>{t.category} · {t.difficulty} · Importance {t.importance}/5 · Priority {t.priority}</p>
        {open && <Button variant="outline" onClick={()=>open({topic:t.name})}>Topic resources</Button>}{test && <Button variant="outline" onClick={()=>test({topic:t.name})}>Test Your Knowledge</Button>}<p>{t.reason}</p><p>Target · {t.target}</p><p>Prerequisites · {t.prerequisites.join(", ")||"None"}</p>
        {!!postings && <p>Listed by {t.demand} of {postings} matching posts</p>}
      </details>)}
    </details>
  </section>;
}

function Schedule({gid,plan,readOnly,update,graded}:{gid:number;plan:Plan;readOnly:boolean;graded:()=>void;update:(id:number,status:string)=>void}) {
  const {coach,timing,progress,goal}=plan;
  const entries=plan.topics.flatMap(topic=>topic.tasks.filter(t=>!t.carried).map(task=>({topic,task})));
  const weekOf=(day:string)=>Math.floor((Date.parse(day)-Date.parse(timing.start))/604800000);
  const weeks=Array.from(new Set(entries.map(e=>weekOf(e.task.day))));
  const [focus,test]=useState<Focus>();
  const [selection,open]=useState<Selection>();
  const [week,setWeek]=useState(()=>weekOf(entries.find(e=>e.task.status!=="completed")?.task.day??timing.start));
  const current=entries.filter(e=>weekOf(e.task.day)===week);
  const carry=plan.topics.flatMap(t=>t.tasks).filter(t=>t.carried).reduce((sum,t)=>sum+t.minutes,0);
  return <>
    <section className="rounded-2xl bg-gradient-to-br from-indigo-700 to-violet-800 text-white p-6 space-y-4">
      <p className="text-xs font-semibold uppercase tracking-widest">Roadmap · Version {plan.version}</p>
      <Button variant="secondary" onClick={()=>open("saved")}>Saved resources</Button>
      <h2 className="text-2xl font-bold">{goal.role}</h2><p>{goal.objective}</p>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        <div><BookOpen size={18}/><strong className="text-xl">{timing.total/60} h</strong><p className="text-sm">Estimated work</p></div>
        <div><CalendarDays size={18}/><strong>{fmt(timing.finish)}</strong><p className="text-sm">Planned finish</p></div>
        <div><CheckCircle2 size={18}/><strong>{share(progress.percent,progress.completed)}</strong><p className="text-sm">{progress.completed/60} h completed</p></div>
      </div>
      <div className="h-2 rounded-full bg-white/20 overflow-hidden"><div className="bg-emerald-300 h-full" style={{width:progress.percent+"%"}}/></div>
      <p className="text-sm">Progress measures study time marked complete, not verified mastery. {carry>0 && carry/60+" h carried over."}</p>
    </section>
    {timing.shortfall>0 && <div className="rounded-xl border border-amber-400/50 bg-amber-50 p-4 text-amber-950 dark:bg-amber-950/40 dark:text-amber-100">
      <strong>At generation, the deadline was short by {timing.shortfall/60} hours.</strong>
      <p>{timing.remaining/60} h of work and {timing.capacity/60} h available by {fmt(goal.target)}. Aim for {fmt(timing.finish)} or edit the goal to reduce scope.</p>
    </div>}
    <section className={panel+" space-y-3"}>
      <p className={muted}>{coach.ai?"AI coaching":"Curriculum guidance"}{!coach.ai && goal.ai?" · AI unavailable or topic outside catalogue":""}</p>
      <h2 className="font-semibold text-xl">Focus on {coach.focus}</h2>
      <p>{coach.advice}</p><p>{coach.relevance}</p>
      <p><strong>Outcome</strong> · {coach.objective}</p>
      <p><strong>Exercise</strong> · {coach.exercise}</p>
      <p><strong>Portfolio</strong> · {coach.project}</p>
    </section>
    <section className={panel+" space-y-4"}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-xl font-semibold">Weekly plan</h2>
        {!!weeks.length && <div className="flex items-center gap-2">
          <Button variant="outline" onClick={()=>setWeek(week-1)} disabled={!weeks.includes(week-1)}>Previous</Button>
          <select aria-label="Study week" className={field+" max-w-32"} value={week} onChange={e=>setWeek(+e.target.value)}>
            {weeks.map(w=><option key={w} value={w}>Week {w+1}</option>)}
          </select>
          <Button variant="outline" onClick={()=>setWeek(week+1)} disabled={!weeks.includes(week+1)}>Next</Button>
        </div>}
      </div>
      <p className={muted}>{goal.hours} h per day · First {goal.days} days of each seven-day block from {fmt(timing.start)} · {goal.format} · {goal.language} · {goal.cost}</p>
      {!weeks.length && <p>All planned hours carried over from your previous version.</p>}
      {Array.from(new Set(current.map(e=>e.task.day))).map(day=>
        <div key={day}>
          <h3 className="mb-2 font-semibold">{fmt(day)}</h3>
          {current.filter(e=>e.task.day===day).map(({topic:t,task:s})=>
            <article key={s.id} className="mb-3 rounded-xl bg-slate-50 dark:bg-white/5 p-4 grid gap-3 sm:grid-cols-[1fr_10rem]">
              <div>
                <p className={muted}>{t.difficulty} · {s.minutes} min · Session {s.step+1}</p>
                <h4 className="font-semibold">{t.name}</h4>
                <p className="text-sm my-1">{s.activity}</p>
                <Button size="sm" variant="outline" onClick={()=>open({topic:t.name,task:s.id})}>Learning resources</Button>
                <Button size="sm" variant="outline" onClick={()=>test({topic:t.name,task:s.id})}>Test Your Knowledge</Button>
                <details className={muted}><summary className="cursor-pointer font-medium">Outcome and prerequisites</summary>
                  <p>{t.description} {t.objective}.</p>
                  <p>First complete · {t.prerequisites.join(", ")||"No prerequisites"}</p>
                </details>
              </div>
              <select className={field+" self-start"} aria-label={t.name+" session "+(s.step+1)} value={s.status} disabled={readOnly} onChange={e=>update(s.id,e.target.value)}>
                <option value="pending">Pending</option><option value="in_progress">In progress</option><option value="completed">Completed</option>
              </select>
            </article>)}
        </div>)}
    </section>
    <Review data={plan} open={open} test={test}/>
    {focus && <Knowledge focus={focus} path={`/career/goals/${gid}/plans/${plan.id}`} readOnly={readOnly} graded={graded} close={()=>test(undefined)} revise={attempt=>{open({topic:focus.topic,attempt});test(undefined)}}/>}
    {selection && <LearningResources path={`/career/goals/${gid}/plans/${plan.id}`} selection={selection} close={()=>open(undefined)}/>}
  </>;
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
    if(!active || (current && !window.confirm("Create a new version? Previous versions stay read-only. Completed time carries over for matching topics in the same role."))) return;
    void run("Building your schedule and coaching notes",async()=>{
      await api.post(path+"/plans",{revision:active.revision,previous:current?.id});
      await open(active);
    });
  }
  function update(id:number,status:string) {
    if(!plan) return;
    const url=path+"/plans/"+plan.id;
    void run("Saving progress",async()=>{
      await api.patch(url+"/tasks/"+id,{status});
      setPlan(await api.get<Plan>(url));
    });
  }
  const section:Tab=active && !active.archived && current?tab:"roadmap";
  async function refreshPlan() {
    // Today's Plan already saved the change. This only refreshes the copy behind My Roadmap.
    if(current) await api.get<Plan>(path+"/plans/"+current.id).then(setPlan).catch(()=>undefined);
  }
  return <div className="mx-auto max-w-5xl space-y-5 text-slate-900 dark:text-slate-100 [overflow-wrap:anywhere]">
    {/* The dashboard background is dark in both themes. */}
    <div className="flex items-center gap-3 text-white"><Route className="text-indigo-400"/><h1 className="text-2xl font-bold">Career Roadmap</h1></div>
    <p className="text-sm text-slate-300">Plan from your current skills, practise in manageable sessions and track your preparation.</p>
    {busy && <p role="status" className="sticky top-2 z-10 rounded-xl bg-indigo-700 text-white p-3">{busy}…</p>}
    {error && <div role="alert" className="p-3 rounded-lg border border-red-400 bg-white dark:bg-slate-900">{error} <Button variant="outline" onClick={()=>run("Refreshing",()=>load(selected))}>Refresh</Button></div>}
    <fieldset className="min-w-0 space-y-5" disabled={!!busy}>
      {catalog && profile && form ? <GoalForm initial={form==="edit"?active:undefined} catalog={catalog} detected={profile} save={save} cancel={()=>setForm(undefined)}/> :
      catalog && <>
        <section className={panel+" flex flex-wrap items-center gap-3"}>
          {goals.length>0 ? <select className={field+" flex-1 basis-44"} aria-label="Career goal" value={selected??""} onChange={e=>{
            const next=goals.find(g=>g.id===+e.target.value);
            if(next) void run("Opening goal",()=>open(next));
          }}>{goals.map(g=><option key={g.id} value={g.id}>{g.role} · {g.target} · #{g.id}{g.archived?" (Archived)":""}</option>)}</select>:
          <p className="flex-1">Create your first goal with or without a resume.</p>}
          <Button className={primary} onClick={()=>setForm("new")}><Plus size={16}/>New goal</Button>
          {active && !active.archived && <>
            <Button variant="outline" onClick={()=>setForm("edit")}>Edit</Button>
            <Button variant="outline" onClick={()=>{
              if(window.confirm("Archive this goal? Its plans will remain available as read-only history."))
                void run("Archiving",async()=>{await api.post(path+"/archive");await load()});
            }}>Archive</Button>
          </>}
        </section>
        {active && <>
          <section className={panel+" space-y-3"}>
            <h2 className="font-semibold text-xl">{active.role}{active.archived?" · Archived":""}</h2>
            <p>{active.objective}</p>
            <p className={muted}>Target {fmt(active.target)} · {active.level} · {active.hours} h/day · {active.days} days/week</p>
            {analysis && current && <p>Goal changed. Your existing plan still uses the previous settings.</p>}
            <div className="flex gap-3 flex-wrap items-center">
              {!active.archived && <Button className={primary} onClick={generate}>{current?"Regenerate roadmap":"Generate roadmap"}</Button>}
              {current && <select className={field+" sm:max-w-xs"} aria-label="Roadmap history" value={plan?.id} onChange={e=>{
                const id=e.target.value;
                go("roadmap");
                void run("Opening version",async()=>setPlan(await api.get<Plan>(path+"/plans/"+id)));
              }}>{versions.map(v=><option key={v.id} value={v.id}>Version {v.version} · {new Date(v.created).toLocaleString()}</option>)}</select>}
            </div>
            {plan && (active.archived || plan.id!==current?.id) && <p>Read-only history</p>}
          </section>
          {current && !active.archived && <nav aria-label="Career roadmap sections" className="flex gap-1 overflow-x-auto rounded-xl border border-slate-200 bg-white p-1 dark:border-white/10 dark:bg-slate-900">
            {tabs.map(([id,label])=><button key={id} type="button" aria-current={section===id?"page":undefined} onClick={()=>go(id)}
              className={"whitespace-nowrap rounded-lg px-3 py-2 text-sm font-medium "+(section===id?"bg-indigo-600 text-white":"hover:bg-slate-100 dark:hover:bg-white/10")}>{label}</button>)}
          </nav>}
          {section==="roadmap" && <>
            {analysis && <Review data={analysis}/>}
            {current && plan?.id===current.id && !active.archived && <RoadmapChanges path={path} version={`${current.id}-${active.revision}-${plan.progress.completed}-${quizzes}`} applied={()=>void run("Opening your updated roadmap",()=>open(active))}/>}
            {plan && <Schedule gid={active.id} key={plan.id} plan={plan} readOnly={active.archived || plan.id!==current?.id} update={update} graded={()=>setQuizzes(n=>n+1)}/>}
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
