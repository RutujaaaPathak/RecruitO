import {Bookmark,Check,CircleDashed,EyeOff,ThumbsDown,ThumbsUp,X} from "lucide-react";
import {useEffect,useRef,type ReactNode} from "react";
import {Button} from "@/components/ui/button";
import {api} from "../../../lib/api";
import {deadlineText,parseApiDate} from "../../../lib/datetime";
import {Panel,Tag} from "../../../components/system";
import {button,check} from "../../../components/system/styles";
import {cn} from "@/lib/utils";
import {useLoad} from "../projects/shared";
import {quiet} from "../resume/shared";

export {ActionState,Badge,LoadState,day,field,inset,muted,panel,primary,useAction,useLoad} from "../projects/shared";
export {Pick,plural,quiet} from "../resume/shared";

/** Load by key. A new version refreshes in place, so the page does not jump after a change. */
export function useFresh<T>(load:()=>Promise<T>,key:string,version:number) {
  const state=useLoad(load,key),seen=useRef(version),{reload}=state;
  useEffect(()=>{if(seen.current!==version) {seen.current=version;void reload()}},[version,reload]);
  return state;
}

export const root="/discovery";
export const get=<T,>(path:string)=>api.get<T>(root+path);
export type Employment="full_time"|"part_time"|"internship"|"contract";
export type Mode="remote"|"hybrid"|"onsite";
export const employments:Record<Employment,string>={full_time:"Full-time",part_time:"Part-time",internship:"Internship",contract:"Contract"};
export const modes:Record<Mode,string>={remote:"Remote",hybrid:"Hybrid",onsite:"On-site"};
export type Facts={employment:Employment|null;mode:Mode|null;employment_label:string|null;mode_label:string|null;pay:string|null;years_min:number|null;graduation_from:number|null;graduation_to:number|null;notes:string[]};
export type State="proven"|"shown"|"partial"|"related"|"listed"|"studied"|"unsettled"|"missing";
export type Match={score:number;values:Record<string,number|null>;eligible:"ok"|"unclear"|"blocked";why:string[];have?:string[];partly?:string[];lack?:string[]};
export type Job={id:number;title:string;company:string|null;company_id:number;location:string|null;experience:string|null;salary:string|null;skills:string[];vacancies:number;preview:string;deadline:string|null;closes_at?:string|null;deadline_timezone?:string|null;posted:string;
  state:"open"|"closed"|"expired";facts:Facts;saved:boolean;collection:number|null;feedback:"good"|"bad"|"hidden"|null;applied:boolean;match?:Match;like?:string|null;
  notes?:string[];unstated?:string[];group?:"match"|"unstated";note?:string};
export type Feed={sections:{key:string;title:string;why:string;total:number;jobs:Job[]}[];cold:boolean;personalised:boolean;tips:{text:string;link:string}[];computed:string;notice:string;weights:{key:string;label:string;weight:number}[];
  resume:{id:number;name:string}|null;goal:{id:number;role:string}|null};
export type Filters={role:string|null;skills:string[];locations:string[];salary:number|null;experience:number|null;graduation:number|null;employment:Employment[];modes:Mode[]};
export const noFilters:Filters={role:null,skills:[],locations:[],salary:null,experience:null,graduation:null,employment:[],modes:[]};
export type Chip={key:keyof Filters;value?:string;text:string};
export type Rule={rule:string;status:"ok"|"unclear"|"blocked";text:string};

/** What every view can do with a job. `changed` reloads the view after a stored change. */
export type Actions={open:(id:number)=>void;apply:(job:{id:number;title:string})=>void;act:(label:string,work:()=>Promise<unknown>)=>void;busy:boolean;picked:number[];pick:(id:number)=>void};

export const tones:Record<State,string>={proven:"Strong",shown:"Strong",partial:"Developing",related:"Developing",listed:"Developing",studied:"Developing",unsettled:"",missing:"Weak"};
export const date=(v:string)=>parseApiDate(v.length===10?v+"T00:00:00":v)?.toLocaleDateString(undefined,{day:"numeric",month:"short",year:"numeric",timeZone:v.length===10?"UTC":undefined})??"";

const marks={good:{Icon:Check,look:"bg-good-tint text-good"},partly:{Icon:CircleDashed,look:"bg-info-tint text-info"},missing:{Icon:X,look:"bg-sunken text-soft"},plain:{Icon:undefined,look:"bg-sunken text-soft"}};
export function Skills({label,items,mark="plain"}:{label:string;items?:string[];mark?:keyof typeof marks}) {
  const {Icon,look}=marks[mark];
  return items?.length?<p className="flex flex-wrap items-center gap-1.5 text-sm"><span className="mr-0.5 text-soft">{label}</span>{items.map(s=><span key={s} className={cn("inline-flex min-h-6 items-center gap-1 rounded-md px-2 text-xs font-medium",look)}>{Icon&&<Icon size={12} aria-hidden/>}{s}</span>)}</p>:null;
}

/** One job as a row of a list. `lead` marks the one row whose Apply button stands out. */
export function JobCard({job,actions,lead,children}:{job:Job;actions:Actions;lead?:boolean;children?:ReactNode}) {
  const {open,apply,act,busy,picked,pick}=actions,f=job.facts,m=job.match;
  const facts=[f.mode_label,f.employment_label,f.pay??"Pay not stated",job.experience].filter(Boolean);
  // The skills are listed below, so the reason that only repeats them is left out.
  const why=(m?.why??[]).filter(w=>!(m?.have?.length&&w.startsWith("You have shown "))).slice(0,3);
  const tone=!m||m.eligible==="blocked"?"warn":m.score>=.6?"good":m.score>=.4?"info":"neutral";
  return <article className="space-y-3 px-5 py-5">
    <div className="flex items-start justify-between gap-4"><div className="min-w-0"><h3 className="text-base font-semibold tracking-[-0.01em]">{job.title}</h3><p className="mt-0.5 text-sm text-soft">{job.company??"Company not stated"} · {job.location||"Location not stated"}</p>
        <p className="mt-1 text-sm">{facts.join(" · ")}</p></div>
      <div className="flex shrink-0 flex-wrap justify-end gap-2">{job.state!=="open"&&<Tag tone="warn">{job.state==="closed"?"Closed":"Deadline passed"}</Tag>}{m&&<Tag tone={tone}>{m.eligible==="blocked"?"Rule not met":`Fit ${Math.round(100*m.score)}`}</Tag>}</div></div>
    {why.length>0&&<p className="max-w-[80ch] text-sm text-soft">{why.join(" ")}</p>}
    {m?<div className="flex flex-wrap gap-x-5 gap-y-2"><Skills label="You have shown" mark="good" items={m.have}/><Skills label="To prove" mark="partly" items={m.partly}/><Skills label="Missing" mark="missing" items={m.lack}/></div>:<Skills label="Skills" items={job.skills}/>}
    {!!job.unstated?.length&&<p className="text-sm font-medium">The listing does not state: {job.unstated.join(", ")}.</p>}
    {job.notes?.map(n=><p key={n} className="text-sm text-soft">{n}</p>)}{children}
    <div className="flex flex-wrap items-center gap-2">
      {job.applied?<Tag tone="good">Applied</Tag>:job.state==="open"&&<button type="button" className={lead?button.primary:button.secondary} disabled={busy} onClick={()=>apply(job)}>Apply Now</button>}
      <button type="button" className={button.secondary} aria-label={"Details of "+job.title} onClick={()=>open(job.id)}>Details</button>
      <button type="button" className={button.secondary} disabled={busy} aria-pressed={job.saved} aria-label={(job.saved?"Remove from saved: ":"Save ")+job.title} onClick={()=>act(job.saved?"Removing":"Saving",()=>job.saved?api.del(`${root}/saved/${job.id}`):api.put(`${root}/saved/${job.id}`,{}))}><Bookmark size={16} aria-hidden fill={job.saved?"currentColor":"none"}/>{job.saved?"Saved":"Save"}</button>
      <label className="flex min-h-9 items-center gap-2 px-1 text-sm"><input type="checkbox" className={check} checked={picked.includes(job.id)} disabled={!picked.includes(job.id)&&picked.length>=4} onChange={()=>pick(job.id)}/>Compare</label>
      <p className="text-xs text-soft sm:ml-auto">Posted {date(job.posted)}{job.deadline&&` · Apply by ${deadlineText(job.deadline,job.closes_at,job.deadline_timezone)}`}</p></div>
    {m&&<details className="text-sm"><summary className="rc-focus w-fit cursor-pointer rounded text-soft hover:text-ink" aria-label={"Not right for you? "+job.title}>{job.feedback==="good"?"You asked for more like this":job.feedback==="bad"?"You asked for fewer like this":"Not right for you?"}</summary>
      <div className="mt-2 flex flex-wrap gap-2">{([["good","More like this",ThumbsUp],["bad","Fewer like this",ThumbsDown],["hidden","Not interested",EyeOff]] as const).map(([v,label,Icon])=>
        <button key={v} type="button" className={button.small} disabled={busy} aria-pressed={job.feedback===v} aria-label={`${label}: ${job.title}`} onClick={()=>act("Saving your choice",()=>job.feedback===v?api.del(`${root}/feedback/${job.id}`):api.put(`${root}/feedback/${job.id}`,{verdict:v}))}><Icon size={14} aria-hidden fill={job.feedback===v?"currentColor":"none"}/>{label}</button>)}
        <button type="button" className={button.small} disabled={busy} aria-label={`Hide ${job.company??"this company"}`} onClick={()=>{if(window.confirm(`Hide every job from ${job.company??"this company"}? You can undo this under Saved.`)) act("Hiding",()=>api.put(`${root}/hidden/${job.company_id}`))}}>Hide company</button></div></details>}
  </article>;
}

type List={jobs:Job[];actions:Actions;lead?:boolean;extra?:(j:Job)=>ReactNode};
export function Rows({jobs,actions,lead,extra}:List) {
  const first=lead?jobs.find(j=>!j.applied&&j.state==="open")?.id:undefined;
  return <div className="divide-y divide-line border-t border-line">{jobs.map(j=><JobCard key={j.id} job={j} actions={actions} lead={j.id===first}>{extra?.(j)}</JobCard>)}</div>;
}
export function Cards(list:List) {
  return list.jobs.length?<Panel className="overflow-hidden [&>div]:border-t-0"><Rows {...list}/></Panel>:null;
}
export function Pages({page,size,total,go}:{page:number;size:number;total:number;go:(p:number)=>void}) {
  const last=Math.max(1,Math.ceil(total/size));
  return last>1?<div className="flex items-center gap-3 text-ink"><Button size="sm" variant="outline" className={quiet} disabled={page<=1} onClick={()=>go(page-1)}>Previous</Button><span className="text-sm">Page {page} of {last}</span><Button size="sm" variant="outline" className={quiet} disabled={page>=last} onClick={()=>go(page+1)}>Next</Button></div>:null;
}
export function Toggles<T extends string>({label,options,value,change}:{label:string;options:Record<T,string>;value:T[];change:(v:T[])=>void}) {
  return <fieldset><legend className="text-sm font-medium">{label}</legend><div className="mt-1 flex flex-wrap gap-x-4 gap-y-1">{(Object.keys(options) as T[]).map(k=><label key={k} className="flex items-center gap-2 text-sm"><input type="checkbox" checked={value.includes(k)} onChange={e=>change(e.target.checked?[...value,k]:value.filter(x=>x!==k))}/>{options[k]}</label>)}</div></fieldset>;
}
/** Comma separated words, kept as typed until the field is left. */
export const words=(v:string)=>v.split(",").map(x=>x.trim()).filter(Boolean);
