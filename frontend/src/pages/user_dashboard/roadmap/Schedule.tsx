import { useState, type ReactNode } from "react";
import { Check, ChevronLeft, ChevronRight, CircleDot } from "lucide-react";
import { Notice, Panel, PanelHeader, Progress, Tag } from "../../../components/system";
import { button, control } from "../../../components/system/styles";
import { cn } from "@/lib/utils";
import { Knowledge, type Focus } from "../Knowledge";
import { LearningResources, type Selection } from "../LearningResources";
import { Skills } from "./Skills";
import { count, daysBetween, inHours, local, localToday, long, short, type Plan, type Task, type Topic } from "./types";

type Entry={topic:Topic;task:Task};
const title=(e:Entry)=>`${e.topic.name}, session ${e.task.step+1}`;

/** When a session is planned, seen from today. */
function when(day:string) {
  const n=daysBetween(localToday(),day);
  return n===0?"Planned for today":n===1?"Planned for tomorrow":n>0?`Planned for ${short(day)}`:`Planned for ${short(day)}, ${count(-n,"day")} ago`;
}

export function Schedule({gid,plan,readOnly,update,graded,children}:{children?:ReactNode;gid:number;plan:Plan;readOnly:boolean;graded:()=>void;update:(id:number,status:string)=>void}) {
  const {coach,timing,goal}=plan, today=localToday();
  const entries:Entry[]=plan.topics.flatMap(topic=>topic.tasks.filter(t=>!t.carried).map(task=>({topic,task})));
  const weekOf=(day:string)=>Math.floor(daysBetween(timing.start,day)/7);
  const weeks=Array.from(new Set(entries.map(e=>weekOf(e.task.day)))).sort((a,b)=>a-b);
  const open=entries.filter(e=>e.task.status!=="completed").sort((a,b)=>a.task.day.localeCompare(b.task.day));
  const next=open.find(e=>e.task.status==="in_progress")??open[0];
  const [focus,test]=useState<Focus>();
  const [selection,find]=useState<Selection>();
  const [week,setWeek]=useState(()=>next?weekOf(next.task.day):weeks[0]??0);
  const at=weeks.indexOf(week), shown=entries.filter(e=>weekOf(e.task.day)===week);
  const range=(w:number)=>{const days=entries.filter(e=>weekOf(e.task.day)===w).map(e=>e.task.day).sort();return days.length?`${short(days[0])} to ${short(days[days.length-1])}`:""};
  const finished=shown.filter(e=>e.task.status==="completed").length;
  const help=({topic,task}:Entry)=><>
    <button type="button" className={button.secondary} onClick={()=>find({topic:topic.name,task:task.id})}>Learning resources</button>
    <button type="button" className={button.secondary} onClick={()=>test({topic:topic.name,task:task.id})}>Test Your Knowledge</button>
  </>;
  return <>
    {timing.shortfall>0 && <Notice tone="warn"><strong className="font-semibold">This plan needs {inHours(timing.shortfall)} more than you had before your target date.</strong>
      <p className="mt-1">It has {inHours(timing.remaining)} of work, and {inHours(timing.capacity)} were available by {long(goal.target)}. Aim for {long(timing.finish)}, or edit the goal to study more or cover less.</p></Notice>}

    {!readOnly && next && <Panel aria-labelledby="up-next" className="border-l-4 border-l-sun px-5 py-5">
      <p className="text-xs font-medium text-faint">Up next</p>
      <h2 id="up-next" className="mt-1 text-xl font-semibold tracking-[-0.015em]">{title(next)}</h2>
      <p className="mt-1 text-[15px]">{next.task.activity}</p>
      <p className="mt-1 text-sm text-soft">{next.task.minutes} min · {when(next.task.day)}</p>
      <div className="mt-4 flex flex-wrap gap-2"><button type="button" className={button.primary} onClick={()=>update(next.task.id,"completed")}>Mark as done</button>{help(next)}</div>
      <details className="mt-4 text-sm"><summary className="rc-focus w-fit cursor-pointer rounded font-medium text-brand-ink">How to study {coach.focus}</summary>
        <div className="mt-3 max-w-[72ch] space-y-2 text-soft"><p>{coach.advice}</p><p>{coach.relevance}</p>
          <p><strong className="font-medium text-ink">You should be able to:</strong> {coach.objective}</p>
          <p><strong className="font-medium text-ink">Exercise:</strong> {coach.exercise}</p>
          <p><strong className="font-medium text-ink">For your portfolio:</strong> {coach.project}</p>
          <p className="text-xs text-faint">{coach.ai?"Written by AI for this goal.":goal.ai?"AI was not available for this topic, so this comes from the RecruitO curriculum.":"From the RecruitO curriculum."}</p></div></details>
    </Panel>}
    {!readOnly && !next && !!entries.length && <Notice tone="good">You have finished every session in this roadmap.</Notice>}
    {children}

    <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_300px]">
      <Panel aria-label="Weekly plan">
        <div className="flex flex-wrap items-center justify-between gap-3 px-5 pt-4">
          <h2 className="text-[15px] font-semibold tracking-normal">Weekly plan</h2>
          {weeks.length>0 && <div className="flex items-center gap-1">
            <button type="button" className={button.icon} aria-label="Previous week" onClick={()=>setWeek(weeks[at-1])} disabled={at<=0}><ChevronLeft size={18} aria-hidden/></button>
            <select aria-label="Study week" className={control} value={week} onChange={e=>setWeek(+e.target.value)}>
              {weeks.map(w=><option key={w} value={w}>Week {w+1} · {range(w)}</option>)}
            </select>
            <button type="button" className={button.icon} aria-label="Next week" onClick={()=>setWeek(weeks[at+1])} disabled={at<0||at===weeks.length-1}><ChevronRight size={18} aria-hidden/></button>
          </div>}
        </div>
        {weeks.length?<div className="space-y-2 px-5 pb-4 pt-2"><p className="text-sm text-soft">{finished} of {count(shown.length,"session")} done this week</p>
          <Progress value={shown.length?Math.round(100*finished/shown.length):0} label="Sessions done this week"/></div>
          :<p className="px-5 py-4 text-sm text-soft">Everything you planned was already done in an earlier version.</p>}
        {Array.from(new Set(shown.map(e=>e.task.day))).map(day=>{
          const list=shown.filter(e=>e.task.day===day), late=day<today && list.some(e=>e.task.status!=="completed");
          return <section key={day} aria-label={long(day)} className="border-t border-line">
            <h3 className={cn("flex items-center gap-2 px-5 pb-1 pt-3.5 text-sm font-medium tracking-normal",day===today?"text-ink":"text-soft")}>
              {local(day).toLocaleDateString(undefined,{weekday:"long",day:"numeric",month:"short"})}
              {day===today && <Tag tone="brand">Today</Tag>}{late && !readOnly && <Tag tone="warn">Not finished</Tag>}</h3>
            {list.map(e=>{
              const {topic:t,task:s}=e, done=s.status==="completed", started=s.status==="in_progress";
              return <article key={s.id} className="flex gap-3.5 px-5 py-3">
                <button type="button" aria-pressed={done} aria-label={"Done: "+title(e)} disabled={readOnly} onClick={()=>update(s.id,done?"pending":"completed")}
                  className="rc-focus -m-2.5 grid size-11 shrink-0 place-items-center rounded-full disabled:cursor-not-allowed">
                  <span className={cn("grid size-6 place-items-center rounded-full border-2 transition-colors",done?"border-good bg-good text-surface":started?"border-brand text-brand-ink":"border-line-strong text-transparent",!readOnly&&!done&&"hover:border-good")}>
                    {started?<CircleDot size={14} aria-hidden/>:<Check size={14} strokeWidth={3} aria-hidden/>}</span></button>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-1"><h4 className={cn("text-[15px] font-medium tracking-normal",done&&"text-soft")}>{title(e)}</h4>
                    {started && <Tag tone="brand">Started</Tag>}{done && <Tag tone="good">Done</Tag>}</div>
                  <p className="mt-0.5 text-sm text-soft">{s.activity}</p>
                  <details className="mt-1.5 text-sm"><summary className="rc-focus w-fit cursor-pointer rounded text-brand-ink">Resources and quiz</summary>
                    <div className="mt-2 space-y-3 text-soft"><p>{t.description}</p><p><strong className="font-medium text-ink">Learn first:</strong> {t.prerequisites.join(", ")||"nothing, you can start here"}</p>
                      <div className="flex flex-wrap gap-2">{help(e)}{!readOnly && !done && <button type="button" className={button.secondary} onClick={()=>update(s.id,started?"pending":"in_progress")}>{started?"Mark as not started":"Mark as started"}</button>}</div></div></details>
                </div>
                <span className="shrink-0 pt-0.5 text-sm tabular-nums text-faint">{s.minutes} min</span>
              </article>;
            })}
          </section>;
        })}
      </Panel>

      <Panel aria-labelledby="your-path">
        <PanelHeader id="your-path" title="Your path"/>
        <p className="px-5 text-sm text-soft">{count(plan.topics.length,"topic")}, in the order to learn them.</p>
        <ol className="px-3 pb-3 pt-3">{plan.topics.map((t,i)=>{
          const total=t.tasks.reduce((n,s)=>n+s.minutes,0), done=t.tasks.filter(s=>s.status==="completed").reduce((n,s)=>n+s.minutes,0);
          const own=t.tasks.filter(s=>!s.carried), days=own.map(s=>s.day).sort(), all=total>0&&done===total, here=t.name===next?.topic.name;
          const to=(own.find(s=>s.status!=="completed")??own[0])?.day;
          return <li key={t.name} className="relative">
            {i<plan.topics.length-1 && <span aria-hidden className={cn("absolute bottom-[-10px] left-[19px] top-[34px] w-0.5",all?"bg-good":"bg-line-strong")}/>}
            <button type="button" disabled={!to} aria-current={here?"step":undefined} onClick={()=>to&&setWeek(weekOf(to))} className={cn("rc-focus flex w-full gap-3 rounded-lg px-2 py-2 text-left transition-colors enabled:hover:bg-sunken",here&&"bg-brand-tint")}>
              <span aria-hidden className={cn("relative z-[1] mt-px grid size-6 shrink-0 place-items-center rounded-full border-2 text-[11px] font-semibold tabular-nums",all?"border-good bg-good text-surface":here?"border-brand bg-brand text-on-brand":"border-line-strong bg-surface text-soft")}>{all?<Check size={13} strokeWidth={3}/>:i+1}</span>
              <span className="min-w-0"><span className="block text-sm font-medium text-ink">{t.name}</span>
                <span className="block text-xs text-soft">{all?"Done":[done>0?`${inHours(done)} of ${inHours(total)} done`:inHours(total),days.length?days[0]===days[days.length-1]?short(days[0]):`${short(days[0])} to ${short(days[days.length-1])}`:""].filter(Boolean).join(" · ")}</span></span>
            </button></li>;
        })}</ol>
      </Panel>
    </div>

    <Skills data={plan} open={find} test={test}/>
    {focus && <Knowledge focus={focus} path={`/career/goals/${gid}/plans/${plan.id}`} readOnly={readOnly} graded={graded} close={()=>test(undefined)} revise={attempt=>{find({topic:focus.topic,attempt});test(undefined)}}/>}
    {selection && <LearningResources path={`/career/goals/${gid}/plans/${plan.id}`} selection={selection} close={()=>find(undefined)}/>}
  </>;
}
