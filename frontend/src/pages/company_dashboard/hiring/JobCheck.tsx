import {useState} from "react";
import {ActionState,Badge,Button,muted,plural,post,useAccess,useAction} from "./shared";
type Result={issues:{code:string;level:string;message:string;suggestion:string}[];requirements:{text:string;kind:string;importance:string}[];note:string;audience:{count:number|null;text:string}|null};
/** Checks the text in the form. It never changes the listing. */
export function JobCheck({listing}:{listing:()=>Record<string,unknown>}) {
  const {access,can}=useAccess(),[r,setR]=useState<Result>(),a=useAction();
  if(!access||!can("jobs")) return null;
  return <section aria-label="Listing check" className="space-y-3 rounded-xl border border-line p-4 text-sm"><div className="flex flex-wrap items-center justify-between gap-2"><h3 className="font-semibold">Check this listing</h3><Button type="button" size="sm" variant="outline" disabled={a.busy} onClick={()=>void a.act(async()=>{setR(await post("/jobs/check",listing()) as unknown as Result)})}>{r?"Check again":"Check"}</Button></div><ActionState {...a}/>
    {r&&<div role="status" className="space-y-3"><p>{r.issues.length?`${plural(r.issues.length,"suggestion")}`:"Nothing to improve was found."}</p><ul className="space-y-2">{r.issues.map((i,n)=><li key={n}><Badge tone={i.level==="important"?"Weak":i.level==="suggested"?"Developing":""}>{i.level}</Badge> {i.message}<br/><span className={muted}>{i.suggestion}</span></li>)}</ul>{r.audience&&<p>{r.audience.text}</p>}<details><summary className="cursor-pointer font-medium">What RecruitO reads as requirements ({r.requirements.length})</summary><ul className="mt-1 list-disc pl-5">{r.requirements.map((q,n)=><li key={n}>{q.text} <span className={muted}>({q.importance})</span></li>)}</ul></details><p className={muted}>{r.note}</p></div>}</section>;
}
