import {useState,type ReactNode} from "react";
import {api} from "../../../lib/api";
import {Badge,field,inset,muted} from "../projects/shared";

export {ActionState,Badge,LoadState,day,download,field,inset,message,muted,panel,primary,useAction,useLoad} from "../projects/shared";

export const root="/resume-workspace";
export const get=<T,>(path="")=>api.get<T>(root+path);
export const quiet="text-slate-900 dark:text-white rc:text-ink";

export type Kind="summary"|"education"|"skills"|"experience"|"internships"|"projects"|"certifications"|"achievements"|"leadership"|"custom";
export type Item={id:string;title:string;subtitle:string;place:string;start:string;end:string;link:string;text:string;bullets:string[];tags:string[]};
export type Section={id:string;kind:Kind;title:string;visible:boolean;items:Item[]};
export type Content={contact:{name:string;headline:string;email:string;phone:string;location:string;links:string[]};sections:Section[]};
export type Template="classic"|"modern"|"compact";
export type Version={id:number;name:string;origin:"upload"|"builder"|"copy"|"tailored";template:Template;status:"active"|"archived";default:boolean;current:number;created:string;updated:string;
  file:boolean;parent:number|null;target:number|null;applications:number};
export type Detail=Version&{content:Content;issues:string[];history:{number:number;reason:string;created:string}[]};
export type Overview={versions:Version[];templates:{key:Template;label:string;note:string}[];kinds:Record<Kind,string>;formats:Record<string,string>};
export type State="demonstrated"|"related"|"listed"|"insufficient"|"missing";
export type Importance="mandatory"|"preferred"|"mentioned";
export type Target={id:number;job:number|null;title:string;company:string|null;description?:string;method?:string;notice?:string|null;requirements?:{text:string}[]};
export type Learning=Record<string,{topic:string|null;projects:{key:string;title:string}[]}>;
type Entry={item:string;title:string;supports:string[]};
export type Match={ats:number|null;semantic:{score:number;model:string;fallback:boolean;explanation:string}|null;embeddings:boolean;algorithm:string;
  requirements:{text:string;kind:string;importance:Importance;skills:string[];quote:string|null;origin:string;state:State;reason:string;evidence:{heading:string;title:string;text:string}[]}[];
  counts:Record<Importance,Record<State|"total",number>>;projects:Entry[];experience:Entry[];improvements:{kind:"wording"|"learning";requirement:string;text:string}[]};
export type Proof={source:string;label:string;excerpt:string};

export const origins={upload:"Uploaded",builder:"Built here",copy:"Copy",tailored:"Tailored"} as const;
export const stateNames:Record<State,string>={demonstrated:"Demonstrated",related:"Related work",listed:"Listed only",insufficient:"Not settled",missing:"Missing"};
const stateTones:Record<State,string>={demonstrated:"Strong",related:"Developing",listed:"Developing",insufficient:"",missing:"Weak"};
export const StateBadge=({state}:{state:State})=><Badge tone={stateTones[state]}>{stateNames[state]}</Badge>;
export const blank=():Item=>({id:crypto.randomUUID().replace(/-/g,"").slice(0,10),title:"",subtitle:"",place:"",start:"",end:"",link:"",text:"",bullets:[],tags:[]});
export const plural=(n:number,word:string)=>`${n} ${word}${n===1?"":"s"}`;

export function Pick({label,value,change,children}:{label:string;value:string|number;change:(v:string)=>void;children:ReactNode}) {
  return <label className="block text-sm font-medium">{label}<select className={field} value={value} onChange={e=>change(e.target.value)}>{children}</select></label>;
}
export function VersionPick({versions,value,change,label="Resume version"}:{versions:Version[];value:number;change:(id:number)=>void;label?:string}) {
  return <Pick label={label} value={value} change={v=>change(Number(v))}>{versions.filter(v=>v.status==="active").map(v=><option key={v.id} value={v.id}>{v.name}{v.default?" (default)":""}</option>)}</Pick>;
}
/** Resume text goes to an outside AI service only when this is ticked for the request. */
export function Consent({value,change,what}:{value:boolean;change:(v:boolean)=>void;what:string}) {
  return <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1" checked={value} onChange={e=>change(e.target.checked)}/><span>Also use the external AI service. {what} Without this, everything stays in RecruitO.</span></label>;
}
export function Proofs({items}:{items:Proof[]}) {
  if(!items.length) return null;
  return <details className="text-sm"><summary className="cursor-pointer font-medium">Evidence ({items.length})</summary><ul className="mt-2 space-y-2">{items.map((e,i)=><li key={i} className={inset+" !p-3"}><p className="font-medium">{e.source}: {e.label}</p><p className={muted+" whitespace-pre-wrap"}>{e.excerpt}</p></li>)}</ul></details>;
}
export function Gaps({items}:{items:{requirement:string;topic:string|null;projects:{key:string;title:string}[]}[]}) {
  if(!items.length) return null;
  return <ul className="space-y-2 text-sm">{items.map(g=><li key={g.requirement} className={inset+" !p-3"}><p className="font-medium">{g.requirement}</p>
    <p className="flex flex-wrap gap-x-4 gap-y-1">{g.topic?<><a className="underline" href="/dashboard/career-roadmap">Add {g.topic} to your Career Roadmap</a><a className="underline" href="/dashboard/career-roadmap?view=practice">Practise it</a></>:<span className={muted}>RecruitO has no roadmap topic for this yet.</span>}
      {g.projects.length>0&&<a className="underline" href="/dashboard/projects?view=recommended">Build it: {g.projects.map(p=>p.title).join(", ")}</a>}</p></li>)}</ul>;
}

export function Report({data,learning={}}:{data:Match;learning?:Learning}) {
  const [only,setOnly]=useState<State|"">("");
  const c=data.counts,rows=data.requirements.filter(r=>!only||r.state===only);
  const backed=(k:Importance)=>c[k].demonstrated+c[k].related;
  const gaps=data.requirements.filter(r=>r.kind==="skill"&&r.state==="missing").map(r=>({requirement:r.text,...(learning[r.skills[0]]??{topic:null,projects:[]})}));
  return <div className="space-y-5">
    <dl className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">{([["Mandatory requirements",c.mandatory.total?`${backed("mandatory")} of ${c.mandatory.total}`:"None found",c.mandatory.listed?`${c.mandatory.listed} more only listed`:"shown by described work"],
      ["Preferred requirements",c.preferred.total?`${backed("preferred")} of ${c.preferred.total}`:"None found","shown by described work"],["ATS check",data.ats==null?"Not scored":data.ats+"%",data.ats==null?"the job names no skill":"skills the resume names"],
      ["Semantic similarity",data.semantic?data.semantic.score+"%":"Not available",data.semantic?.fallback?"word overlap, model unavailable":"job sentences compared with your work"]] as const).map(([k,v,n])=>
      <div key={k} className={inset}><dt className={muted}>{k}</dt><dd className="text-xl font-semibold">{v}</dd><dd className={muted}>{n}</dd></div>)}</dl>
    {!data.embeddings&&<p className={muted}>The language model was not available, so only names and words were compared.</p>}
    <div className="flex flex-wrap items-end justify-between gap-3"><h3 className="font-semibold">Requirements</h3><Pick label="Show" value={only} change={v=>setOnly(v as State|"")}><option value="">All ({data.requirements.length})</option>
      {(Object.keys(stateNames) as State[]).map(s=><option key={s} value={s}>{stateNames[s]} ({data.requirements.filter(r=>r.state===s).length})</option>)}</Pick></div>
    {!data.requirements.length&&<p className={muted}>No requirement was recognized in this job text.</p>}
    <ul className="space-y-3">{rows.map((r,i)=><li key={i} className="rounded-xl border border-slate-200 p-3 text-sm dark:border-white/10 rc:rounded-lg rc:border-line"><div className="flex flex-wrap items-center gap-2"><span className="font-medium">{r.text}</span><StateBadge state={r.state}/><span className={muted}>{r.importance}{r.origin==="ai"?" · found by AI, quoted from the job":""}</span></div>
      <p className="mt-1">{r.reason}</p>{(r.evidence.length>0||r.quote)&&<details className="mt-1"><summary className="cursor-pointer">Why</summary><ul className="mt-1 space-y-1">{r.quote&&<li className={muted}>Job: “{r.quote}”</li>}
        {r.evidence.map((e,n)=><li key={n} className={muted}>{[e.heading,e.title].filter(Boolean).join(" · ")}: “{e.text}”</li>)}</ul></details>}</li>)}</ul>
    {([["Relevant experience",data.experience],["Relevant projects",data.projects]] as const).map(([name,list])=>list.length>0&&<div key={name}><h3 className="font-semibold">{name}</h3><ul className="mt-1 list-disc space-y-1 pl-5 text-sm">{list.map(e=><li key={e.item}>{e.title||"Untitled entry"}: <span className={muted}>{e.supports.length?e.supports.join(", "):"supports none of these requirements"}</span></li>)}</ul></div>)}
    {data.improvements.some(i=>i.kind==="wording")&&<div><h3 className="font-semibold">Wording you can improve</h3><ul className="mt-1 list-disc space-y-1 pl-5 text-sm">{data.improvements.filter(i=>i.kind==="wording").map(i=><li key={i.requirement}>{i.text}</li>)}</ul></div>}
    {gaps.length>0&&<div className="space-y-2"><h3 className="font-semibold">Genuine gaps</h3><p className={muted}>Wording cannot fix these. Learn or build first, then add them.</p><Gaps items={gaps}/></div>}
  </div>;
}
