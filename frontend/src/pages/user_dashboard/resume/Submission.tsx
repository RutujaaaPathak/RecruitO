import { apiDate } from "@/lib/datetime";
import {useState} from "react";
import {LoadState,Report,muted,useLoad,type Match} from "./shared";
import {api} from "../../../lib/api";

type Sent={recorded:boolean;notice:string;submitted:string;algorithm?:string;ats?:number|null;resume?:{name:string;text:string}|null;job?:{title:string;company:string|null;description:string|null;skills:string[];experience:string|null};analysis?:Match|null};

function View({id}:{id:number}) {
  const {data,error,reload}=useLoad(()=>api.get<Sent>(`/applications/${id}/submission`),String(id));
  if(!data) return <LoadState error={error} loading={!error&&"Loading…"} retry={reload}/>;
  const block="max-h-72 overflow-auto whitespace-pre-wrap rounded-lg bg-sunken p-3 text-xs";
  return <div className="mt-3 space-y-4 rounded-lg bg-surface p-4 text-sm text-ink [overflow-wrap:anywhere]"><p>{data.notice}</p>
    {data.recorded&&<><p className={muted}>Submitted {apiDate(data.submitted).toLocaleString()} · method {data.algorithm}</p>{data.resume&&<details><summary className="cursor-pointer font-medium">Resume: {data.resume.name}</summary><pre className={block}>{data.resume.text}</pre></details>}
      {data.job&&<details><summary className="cursor-pointer font-medium">Job: {data.job.title}</summary><p className="py-2">{data.job.skills.join(", ")}</p><pre className={block}>{data.job.description||"No description"}</pre></details>}
      {data.analysis&&<details><summary className="cursor-pointer font-medium">Requirement results at that time</summary><div className="pt-3"><Report data={data.analysis}/></div></details>}</>}</div>;
}

export function Submission({id}:{id:number}) {
  const [open,setOpen]=useState(false);
  return <div className="mt-5"><button type="button" aria-expanded={open} className="text-sm text-ink underline" onClick={()=>setOpen(!open)}>{open?"Hide what you submitted":"What you submitted"}</button>{open&&<View id={id}/>}</div>;
}
