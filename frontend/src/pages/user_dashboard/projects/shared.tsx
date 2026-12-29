import {useEffect,useRef,useState} from "react";
import {BASE_URL,api} from "../../../lib/api";
import {useAuthStore} from "../../../store/AuthStore";
import {message} from "../learningShared";

export {Badge,LoadState,Meter,day,field,inset,message,muted,panel,primary,useLoad} from "../learningShared";

export type Citation={id:number;source:string;title:string;path:string|null;start:number|null;end:number|null;commit:string|null;symbol:string|null;repository:string|null;excerpt:string};
export type Resource={skill:string;title:string;url:string;kind:string};
export type Requirement={id:string;text:string;state:"demonstrated"|"partial"|"missing";reason:string;quote:string|null;
  evidence:{source:string;path:string|null;start:number;commit:string|null;attribution:string|null}|null};
export type Review={id:number;number:number;status:string;label:string;created?:string;requirements?:Requirement[];next?:string[];resources?:Resource[];
  mistakes?:{note:string;path?:string;line:number;source:string}[];ai?:{feedback:string;hint:string}|null;method?:string};
export type Milestone={id:number;key:string;title:string;minutes:number;status:"pending"|"in_progress"|"completed";locked:boolean;demonstrated:boolean;reported:boolean;submissions:number;
  needs:{id:number;title:string;done:boolean}[];detail:{requirements:{id:string;text:string;code:string[]}[];tasks:{text:string;done:boolean}[]};review:Review|null};
export type Progress={reported:number;demonstrated:number;milestones:number;shown:number;marked:number};
export type Spec={level:string;hours:number;problem:string;use:string|null;functional:string[];technical:string[];stack:string[];alternatives:string[];requires:string[];develops:string[];
  architecture:string|null;interview:string|null;extensions:string[];deliverables:string[];datasets:{name:string;url:string}[]};
export type Project={id:number;title:string;status:"saved"|"active"|"completed"|"archived";origin:string;goal:number|null;spec:Spec;ai:boolean;family:string;created:string;
  milestones:Milestone[];progress:Progress;roadmap:boolean;repositories:{id:number;name:string;store_code:boolean;ai_code:boolean}[]};
export type Job={status:string;stage:string|null;done:number;total:number;error:string|null;due:string}|null;

export const statusNames={saved:"Saved",active:"Active",completed:"Completed",archived:"Archived"} as const;
export const lines=(c:{start:number|null;end?:number|null})=>c.start?`, line${c.end&&c.end>c.start?`s ${c.start} to ${c.end}`:` ${c.start}`}`:"";
/** A read-only link to the exact version that was analyzed. */
export const source=(repository:string|null,commit:string|null,path:string|null,start?:number|null)=>
  repository&&commit&&path?`https://github.com/${repository}/blob/${commit}/${path.split("/").map(encodeURIComponent).join("/")}${start?"#L"+start:""}`:undefined;

/** One action at a time, with its error and confirmation next to it. */
export function useAction() {
  const [busy,setBusy]=useState("");
  const [error,setError]=useState("");
  const [notice,setNotice]=useState("");
  async function run(name:string,work:()=>Promise<string|void>) {
    setBusy(name);setError("");setNotice("");
    try {setNotice((await work())||"");return true}
    catch(e) {setError(message(e));return false}
    finally {setBusy("")}
  }
  return {busy,error,notice,run};
}
export function ActionState({busy,error,notice}:{busy:string;error:string;notice:string}) {
  return <>{busy&&<p role="status" className="rounded-lg bg-white p-3 text-sm text-slate-900 dark:bg-slate-900 dark:text-slate-100 rc:bg-surface rc:text-ink">{busy}…</p>}
    {error&&<p role="alert" className="rounded-lg border border-red-400 bg-white p-3 text-sm text-slate-900 dark:bg-slate-900 dark:text-slate-100 rc:border-bad/50 rc:bg-surface rc:text-ink">{error}</p>}
    {notice&&<p role="status" className="rounded-lg border border-emerald-500 bg-white p-3 text-sm text-slate-900 dark:bg-slate-900 dark:text-slate-100 rc:border-good/50 rc:bg-surface rc:text-ink">{notice}</p>}</>;
}

/** Ask again while background work is running. Hidden tabs stop asking. */
export function usePoll(active:boolean,reload:()=>Promise<void>|void,ms=1500) {
  const latest=useRef(reload);
  latest.current=reload;
  useEffect(()=>{
    if(!active) return;
    let live=true,timer=0;
    const next=()=>{timer=window.setTimeout(async()=>{
      if(document.visibilityState==="visible") await latest.current();
      if(live) next();
    },ms)};
    next();
    return ()=>{live=false;window.clearTimeout(timer)};
  },[active,ms]);
}

export async function download(path:string,name:string) {
  const {token}=useAuthStore.getState();
  const r=await fetch(BASE_URL+path,{headers:{Authorization:"Bearer "+token}}).catch(()=>{throw new Error("The backend could not be reached. Try again.")});
  if(!r.ok) throw new Error(((await r.json().catch(()=>null)) as {detail?:string}|null)?.detail??"The export failed. Try again.");
  const url=URL.createObjectURL(await r.blob());
  const a=Object.assign(document.createElement("a"),{href:url,download:name});
  a.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}

export function Citations({items}:{items:Citation[]}) {
  if(!items.length) return null;
  return <details className="text-sm"><summary className="cursor-pointer font-medium">Sources ({items.length})</summary>
    <ul className="mt-2 space-y-2">{items.map(c=>{const url=source(c.repository,c.commit,c.path,c.start);return <li key={c.id} className="rounded-lg border border-slate-200 p-3 dark:border-white/10 rc:border-line">
      <p className="font-medium">{url?<a className="underline" href={url} target="_blank" rel="noreferrer">{c.path}{lines(c)}</a>:c.title}{c.symbol&&` · ${c.symbol}`}</p>
      <pre className="mt-1 max-h-40 overflow-auto whitespace-pre-wrap text-xs text-slate-600 dark:text-slate-300 rc:text-soft">{c.excerpt}</pre></li>})}</ul></details>;
}
export function Resources({items}:{items:Resource[]}) {
  if(!items.length) return null;
  return <div className="text-sm"><p className="font-medium">Learning resources</p><ul className="list-disc pl-5">{items.map(r=><li key={r.url}><a className="underline" href={r.url} target="_blank" rel="noreferrer">{r.title}</a> · {r.skill} · {r.kind}</li>)}</ul></div>;
}
export const get=<T,>(path:string)=>api.get<T>("/projects"+path);
/** The milestone to work on now. One that was only marked done comes back once nothing else is open. */
export const upNext=(p:Project)=>p.milestones.find(m=>!m.locked&&!m.demonstrated&&!m.reported)??p.milestones.find(m=>!m.locked&&!m.demonstrated);
