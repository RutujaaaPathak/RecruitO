import {useCallback,useEffect,useRef,useState,type ReactNode} from "react";
import {Button} from "@/components/ui/button";

export const panel="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-white/10 dark:bg-slate-900 rc:rounded-xl rc:border-line rc:bg-surface rc:shadow-panel";
export const field="mt-1 block w-full min-w-0 rounded-lg border border-slate-300 bg-white p-2.5 text-sm text-slate-900 dark:border-white/15 dark:bg-slate-950 dark:text-white rc:border-line-strong rc:bg-surface rc:text-ink";
export const muted="text-sm text-slate-600 dark:text-slate-300 rc:text-soft";
export const primary="bg-indigo-600 text-white hover:bg-indigo-700 rc:bg-brand rc:text-on-brand rc:hover:bg-brand-hover";
export const inset="rounded-xl bg-slate-50 dark:bg-white/5 p-4 rc:rounded-lg rc:bg-sunken";

export type Tab="overview"|"roadmap"|"today"|"practice"|"revision"|"analytics";
/** What another section asks Adaptive Practice to open. */
export type PracticeRequest={topic:string;concept?:string;purpose?:"adaptive"|"revision"};
export type ResourceRequest={topic:string;concept?:string;task?:number};
export type Navigate=(tab:Tab,practice?:PracticeRequest)=>void;

export const message=(e:unknown)=>e instanceof Error?e.message:"Request failed";
export const percent=(p:number|null)=>p===null?"No data":Math.round(p*100)+"%";
export const hours=(minutes:number)=>Math.round(minutes/6)/10+" h";
/** Whole percent of planned time. Some work is never shown as none. */
export const share=(percent:number,minutes:number)=>percent===0&&minutes>0?"<1%":percent+"%";
/** Server days have no time part, so parse them as local days. */
export const day=(d:string)=>new Date(d.length===10?d+"T00:00:00":d).toLocaleDateString(undefined,{month:"short",day:"numeric",year:"numeric"});

/** Load once, keep the last good data while refreshing, and ignore late replies. */
export function useLoad<T>(load:()=>Promise<T>,key:string) {
  const [data,setData]=useState<T>();
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(true);
  const latest=useRef(load);
  latest.current=load;
  const turn=useRef(0);
  const reload=useCallback(async()=>{
    const mine=++turn.current;
    setBusy(true);setError("");
    try {
      const next=await latest.current();
      if(mine===turn.current) setData(next);
    } catch(e) {
      if(mine===turn.current) setError(message(e));
    } finally {
      if(mine===turn.current) setBusy(false);
    }
  },[]);
  useEffect(()=>{
    setData(undefined);
    void reload();
    return ()=>{turn.current++};
  },[key,reload]);
  return {data,setData,error,setError,busy,setBusy,reload};
}

export function LoadState({error,loading,retry}:{error:string;loading:string|false;retry:()=>void}) {
  if(error) return <div role="alert" className="rounded-lg border border-red-400 p-3 text-sm rc:border-bad/50">{error} <Button size="sm" variant="outline" onClick={retry}>Retry</Button></div>;
  return loading?<p role="status" className={muted}>{loading}</p>:null;
}

const tones={
  Weak:"bg-amber-100 text-amber-900 dark:bg-amber-900/40 dark:text-amber-100 rc:bg-warn-tint rc:text-warn",
  Developing:"bg-sky-100 text-sky-900 dark:bg-sky-900/40 dark:text-sky-100 rc:bg-info-tint rc:text-info",
  Strong:"bg-emerald-100 text-emerald-900 dark:bg-emerald-900/40 dark:text-emerald-100 rc:bg-good-tint rc:text-good",
} as Record<string,string>;
export function Badge({children,tone}:{children:ReactNode;tone?:string}) {
  return <span className={"inline-block rounded-md px-2 py-0.5 text-xs font-semibold "+(tones[tone??""]??"bg-slate-200 text-slate-800 dark:bg-white/10 dark:text-slate-100 rc:bg-sunken rc:text-ink")}>{children}</span>;
}

export function Meter({value,label}:{value:number;label:string}) {
  return <div role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(value*100)}
    className="h-2 overflow-hidden rounded-full bg-slate-200 dark:bg-white/10 rc:bg-sunken">
    <div className="h-full rounded-full bg-indigo-600 dark:bg-indigo-400 rc:bg-brand" style={{width:Math.round(value*100)+"%"}}/>
  </div>;
}
