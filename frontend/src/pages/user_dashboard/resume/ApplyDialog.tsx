import {useEffect,useRef,useState} from "react";
import {Button} from "@/components/ui/button";
import {api} from "../../../lib/api";
import {ActionState,LoadState,Report,VersionPick,get,muted,primary,quiet,root,useAction,useLoad,type Learning,type Match,type Overview,type Target} from "./shared";

/** Choose the resume to send and, if wanted, check it first. The sent copy never changes afterwards. */
export function ApplyDialog({job,close,apply}:{job:{id:number;title:string};close:()=>void;apply:(version?:number)=>Promise<void>}) {
  const box=useRef<HTMLDialogElement>(null);
  const {data,error,reload}=useLoad(()=>get<Overview>(),"apply");
  const [picked,setPicked]=useState<number>();
  const [report,setReport]=useState<Match&{learning:Learning;notice:string}>();
  const action=useAction();
  useEffect(()=>{box.current?.showModal()},[]);
  const usable=data?.versions.filter(v=>v.status==="active")??[],vid=picked??usable[0]?.id;
  const send=()=>void action.run("Applying",async()=>{await apply(vid);close()});
  return <dialog ref={box} aria-labelledby="apply-title" onClose={close} className="m-auto max-h-[90vh] w-[min(48rem,94vw)] overflow-y-auto rounded-xl bg-surface p-5 text-ink backdrop:bg-black/60 [overflow-wrap:anywhere]"><div className="space-y-4">
    <h2 id="apply-title" className="text-lg font-semibold">Apply for {job.title}</h2><LoadState error={error} loading={!data&&!error&&"Loading your resumes…"} retry={reload}/>
    {data&&(usable.length?<><VersionPick label="Resume to send" versions={data.versions} value={vid} change={id=>{setPicked(id);setReport(undefined)}}/><p className={muted}>The employer gets this resume as it is now. Later edits do not change your application.</p></>:<p className="text-sm">You have no active resume. You can apply without one, but the application will have no match result. <a className="underline" href="/dashboard/resume">Add a resume</a></p>)}
    {error&&<p className={muted}>You can still apply with your current resume.</p>}
    <div className="flex flex-wrap gap-2"><Button className={primary} disabled={!data&&!error||!!action.busy} onClick={send}>{data&&!usable.length?"Apply without a resume":"Submit application"}</Button>
      {vid&&<Button variant="outline" className={quiet} disabled={!!action.busy} onClick={()=>void action.run("Checking",async()=>{const t=await api.post<Target>(root+"/targets",{job:job.id});setReport(await api.post(root+"/match",{version:vid,target:t.id}))})}>Check match first</Button>}
      {vid&&<a className="self-center text-sm underline" href={`/dashboard/resume?view=match&job=${job.id}`}>Compare versions or tailor</a>}<Button variant="outline" className={quiet} onClick={()=>box.current?.close()}>Cancel</Button></div><ActionState {...action}/>
    {report&&<><p className={muted}>{report.notice}</p><Report data={report} learning={report.learning}/></>}</div></dialog>;
}
