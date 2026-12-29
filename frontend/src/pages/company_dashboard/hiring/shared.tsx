import {createContext,useCallback,useContext,useEffect,useState,type ReactNode} from "react";
import {useSearchParams} from "react-router-dom";
import {Button} from "@/components/ui/button";
import {api} from "../../../lib/api";
import {PageHeader,Tabs as SystemTabs} from "../../../components/system";
import CompanyLayout from "../CompanyLayout";
import {ActionState as Shown,Badge,LoadState,day,download,field,inset,message,muted,panel,primary,useAction as useNamed,useLoad} from "../../user_dashboard/projects/shared";
import {Pick,plural} from "../../user_dashboard/resume/shared";

export {Badge,Button,LoadState,Pick,api,day,download,field,inset,message,muted,panel,plural,primary,useLoad};
/** One action at a time. The text returned by the work is shown as its result. */
export function useAction() {
  const a=useNamed(),run=a.run;
  return {busy:!!a.busy,error:a.error,notice:a.notice,act:(work:()=>Promise<string|void>)=>run("act",work)};
}
export const ActionState=({busy,error,notice}:{busy:boolean;error:string;notice:string})=><Shown busy={busy?"Working":""} error={error} notice={notice}/>;
export const root="/hiring";
export const hget=<T,>(path:string)=>api.get<T>(root+path);
export const post=(path:string,body:unknown={})=>api.post<Record<string,unknown>>(root+path,body);
export const put=(path:string,body:unknown={})=>api.put<Record<string,unknown>>(root+path,body);
export const del=(path:string)=>api.del(root+path);
export const newKey=()=>crypto.randomUUID();

export type Named={id:number;name:string};
export type JobRef={id:number;title:string};
export type Access={company:{id:number;name:string;active:boolean};role:string;label:string;permissions:string[]};
type AccessState={access?:Access;error:string;status?:number;loading:boolean;can:(p:string)=>boolean;reload:()=>void};
const Ctx=createContext<AccessState>({error:"",loading:true,can:()=>true,reload:()=>{}});

/** What this account may do. The server checks every request again, this only decides what is shown. */
export function AccessProvider({children}:{children:ReactNode}) {
  const [s,setS]=useState<{access?:Access;error:string;status?:number;loading:boolean}>({error:"",loading:true});
  const reload=useCallback(()=>{hget<Access>("/access").then(access=>setS({access,error:"",loading:false})).catch(e=>setS({error:message(e),status:(e as {status?:number}).status,loading:false}))},[]);
  useEffect(reload,[reload]);
  // Without an answer the older pages stay reachable, as before teams existed.
  const can=useCallback((p:string)=>s.access?s.access.permissions.includes(p):true,[s.access]);
  return <Ctx.Provider value={{...s,can,reload}}>{children}</Ctx.Provider>;
}
export const useAccess=()=>useContext(Ctx);

export function Page({title,note,need,children,actions,outside}:{title:string;note?:string;need?:string[];children:ReactNode;actions?:ReactNode;outside?:ReactNode}) {
  const {access,error,status,loading,can,reload}=useAccess();
  return <CompanyLayout><div className="mx-auto max-w-7xl space-y-6">
    <PageHeader title={title} text={note}>{access&&actions}</PageHeader>
    {!access&&status===404&&outside?outside:!access?<LoadState error={error} loading={loading&&"Loading"} retry={reload}/>:need&&!need.some(can)?<p role="alert" className={panel}>Your role, {access.label}, has no access to this page. Ask the owner of {access.company.name}.</p>:children}
  </div></CompanyLayout>;
}

export function useView<T extends string>(views:readonly T[],key="view") {
  const [params,setParams]=useSearchParams();
  const view=(views as readonly string[]).includes(params.get(key)??"")?params.get(key) as T:views[0];
  const go=(next:Record<string,string|number|null>)=>{const p=new URLSearchParams(params);Object.entries(next).forEach(([k,v])=>v===null||v===""?p.delete(k):p.set(k,String(v)));setParams(p)};
  return {view,params,go};
}
export function Tabs<T extends string>({items,view,go}:{items:readonly (readonly [T,string])[];view:T;go:(v:T)=>void}) {
  return <SystemTabs label="Sections" items={items} active={view} go={v=>go(v as T)}/>;
}
export function Pager({page,size,total,go}:{page:number;size:number;total:number;go:(p:number)=>void}) {
  const last=Math.max(1,Math.ceil(total/size));
  return last<2?null:<nav aria-label="Pages" className="flex items-center gap-3 text-sm"><Button size="sm" variant="outline" disabled={page<2} onClick={()=>go(page-1)}>Previous</Button><span>Page {page} of {last}</span><Button size="sm" variant="outline" disabled={page>=last} onClick={()=>go(page+1)}>Next</Button></nav>;
}
/** A second click confirms. Nothing with consequences happens on the first one. */
export function Confirm({children,ask,run,disabled,destructive}:{children:ReactNode;ask:string;run:()=>void;disabled?:boolean;destructive?:boolean}) {
  const [open,setOpen]=useState(false);
  if(!open) return <Button size="sm" variant="outline" disabled={disabled} onClick={()=>setOpen(true)}>{children}</Button>;
  return <span role="group" aria-label={ask} className="inline-flex flex-wrap items-center gap-2 rounded-lg bg-warn-tint px-3 py-2 text-sm text-warn">{ask}
    <Button size="sm" variant={destructive?"destructive":"default"} className={destructive?"":primary} disabled={disabled} onClick={()=>{setOpen(false);run()}}>Confirm</Button><Button size="sm" variant="ghost" onClick={()=>setOpen(false)}>Back</Button></span>;
}
export const Text=({label,value,change,rows,...more}:{label:string;value:string;change:(v:string)=>void;rows?:number;type?:string;placeholder?:string;maxLength?:number;min?:number|string;max?:number|string;step?:number|string;required?:boolean})=>
  <label className="block text-sm font-medium">{label}{rows?<textarea className={field} rows={rows} value={value} onChange={e=>change(e.target.value)} placeholder={more.placeholder} maxLength={more.maxLength}/>:<input className={field} value={value} onChange={e=>change(e.target.value)} {...more}/>}</label>;
export const Check=({label,value,change,disabled}:{label:ReactNode;value:boolean;change:(v:boolean)=>void;disabled?:boolean})=>
  <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-0.5 size-4 shrink-0 accent-brand" checked={value} disabled={disabled} onChange={e=>change(e.target.checked)}/><span>{label}</span></label>;
export const Empty=({children}:{children:ReactNode})=><p className={panel+" "+muted}>{children}</p>;
export const words=(text:string)=>text.split(",").map(x=>x.trim()).filter(Boolean);
export const when=(iso:string|null|undefined)=>iso?new Date(iso).toLocaleString(undefined,{dateStyle:"medium",timeStyle:"short"}):"Not set";
export const nice=(s:string)=>{const t=s.replace(/_/g," ");return t[0].toUpperCase()+t.slice(1)};
export const toUtc=(local:string)=>new Date(local).toISOString();
export const zoneName=Intl.DateTimeFormat().resolvedOptions().timeZone||"UTC";

export const stateTone:Record<string,string>={demonstrated:"Strong",related:"Developing",listed:"Developing",insufficient:"",not_shared:"",not_demonstrated:"Weak",
  active:"Developing",selected:"Strong",completed:"Strong",accepted:"Strong",issued:"Developing",approved:"Developing",pending:"Weak",on_hold:"Weak",passed:"Strong",submitted:"Developing",missed:"Weak",not_passed:"Weak"};
export const State=({state,label}:{state:string;label?:string})=><Badge tone={stateTone[state]}>{label??nice(state)}</Badge>;
/** Jobs of this company for pickers. */
export type JobRow={id:number;title:string;status:string;applicants:number};
export const useJobList=()=>useLoad(()=>api.get<(JobRow&{applicant_count?:number})[]>("/jobs").then(rows=>rows.map(({id,title,status,applicant_count})=>({id,title,status:String(status).toLowerCase(),applicants:applicant_count??0}))),"jobs");
export const JobPick=({jobs,value,change,none="Choose a vacancy",open,label="Vacancy"}:{jobs?:JobRow[];value:number|"";change:(id:number|"")=>void;none?:string;open?:boolean;label?:string})=>
  <Pick label={label} value={value} change={v=>change(v?Number(v):"")}><option value="">{none}</option>{(jobs??[]).filter(j=>!open||j.status==="open").map(j=><option key={j.id} value={j.id}>{j.title}{j.status==="open"?"":" (closed)"}</option>)}</Pick>;

export type TeamInfo={owner:{user:number;name:string;email?:string;role:string};members:{id:number;user:number;name:string;email?:string;role:string;status:string;calendar:boolean;since:string;ended:string|null}[];invites:{id:number;email:string;role:string;status:string;expires:string}[];roles:{key:string;label:string;permissions:string[]}[]};
/** People who may review, interview and score. */
export const useReviewers=()=>useLoad(async()=>{const t=await hget<TeamInfo>("/team"),able=new Set(t.roles.filter(r=>r.permissions.includes("evaluate")).map(r=>r.key));
  return [{id:t.owner.user,name:t.owner.name},...t.members.filter(m=>m.status==="active"&&able.has(m.role)).map(m=>({id:m.user,name:m.name}))]},"reviewers");
export function PeoplePick({people,value,change,label}:{people:Named[];value:number[];change:(v:number[])=>void;label:string}) {
  return <fieldset><legend className="text-sm font-medium">{label}</legend><div className="mt-1 flex flex-wrap gap-3">{people.map(p=><Check key={p.id} label={p.name} value={value.includes(p.id)} change={on=>change(on?[...value,p.id]:value.filter(x=>x!==p.id))}/>)}</div></fieldset>;
}
export type AssessmentRow={id:number;title:string;status?:string};
export const useAssessments=()=>useLoad(()=>api.get<AssessmentRow[]>("/assessments"),"assessments");
export type Rubric={id:number;name:string;number:number;criteria:{id:number;name:string;guidance:string;weight:number}[]};
export const useRubrics=()=>useLoad(()=>hget<{rubrics:Rubric[];starter:{name:string;guidance:string;weight:number}[]}>("/rubrics"),"rubrics");
