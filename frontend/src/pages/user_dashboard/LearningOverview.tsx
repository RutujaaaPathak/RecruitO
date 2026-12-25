import {useState} from "react";
import {Button} from "@/components/ui/button";
import {api} from "../../lib/api";
import {LearningCoach} from "./LearningCoach";
import {Badge,LoadState,hours,inset,message,muted,panel,percent,primary,share,useLoad,type Navigate,type ResourceRequest} from "./learningShared";

export type Concept={concept:string;skill:string;name:string;probability:number;answers:number;correct:number;status:string;recurring:boolean;
  change:number|null;advice:string;history:{at:string;probability:number;correct:boolean;level:string}[]};
export type Insights={timezone:string;model:{version:string;source:string};
  measures:{tasks:number;minutes:number;resources:number;assessments:number;score:number|null;knowledge:number|null;judged:number;concepts:number;code_passed:number;code_attempts:number};
  skills:{skill:string;assessed:number;concepts:number;probability:number|null}[];concepts:Concept[];weakest:string[];strongest:string[];
  levels:{level:string;answers:number;correct:number;accuracy:number}[];weeks:{start:string;end:string;answers:number;minutes:number;accuracy:number|null}[];
  compliance:{on_time:number;late:number;waiting:number;postponed:number;percent:number|null};workload:{day:string;count:number}[];
  forecast:{planned:string;target:string;remaining:number;weekly:number|null;finish:string|null;reason:string};
  improvement:{estimate:number|null;concepts:number;accuracy:number|null};backfill:number};

/** Five separate measures. They answer different questions, so they are never combined. */
export function Measures({data}:{data:Insights}) {
  const m=data.measures;
  const cells=[["Task completion",share(m.tasks,m.minutes),hours(m.minutes)+" of study marked complete"],
    ["Resources completed",String(m.resources),"Items you marked finished"],
    ["Assessment score",m.score===null?"No data":m.score+"%",`Average of ${m.assessments} graded sessions`],
    ["Estimated knowledge",percent(m.knowledge),`${m.judged} of ${m.concepts} concepts have enough evidence`],
    ["Verified code",m.code_attempts?`${m.code_passed} of ${m.code_attempts}`:"No data","Compiled programs that passed every sandbox test"]];
  return <dl className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">{cells.map(([name,value,note])=><div key={name} className={inset}>
    <dt className="text-sm font-medium">{name}</dt><dd className="text-2xl font-bold">{value}</dd><dd className="text-xs text-slate-600 dark:text-slate-300">{note}</dd></div>)}</dl>;
}

export function LearningOverview({path,ai,go,resources}:{path:string;ai:boolean;go:Navigate;resources:(r:ResourceRequest)=>void}) {
  const {data,error,setError,busy,setBusy,reload}=useLoad(()=>api.get<Insights|null>(path+"/insights"),path);
  const [notice,setNotice]=useState("");
  async function replay() {
    setBusy(true);setError("");
    try {
      const r=await api.post<{added:number}>("/career/learning/replay");
      setNotice(`${r.added} earlier answers were added to your estimates.`);
      await reload();
    } catch(e) {setError(message(e))} finally {setBusy(false)}
  }
  const named=(keys:string[])=>keys.flatMap(k=>data?.concepts.filter(c=>c.concept===k)??[]);
  return <>
    <section className={panel+" space-y-4"}>
      <h2 className="text-xl font-semibold">Overview</h2>
      <LoadState error={error} loading={!data && busy && "Loading your progress..."} retry={reload}/>
      {notice && <p role="status" className="text-sm font-medium">{notice}</p>}
      {data && <>
        <Measures data={data}/>
        <p className={muted}>These measures are separate on purpose. Finishing a task or resource does not raise estimated knowledge. Only graded answers do.</p>
        {data.backfill>0 && <div className={inset+" flex flex-wrap items-center gap-3 text-sm"}><p className="flex-1 basis-60">{data.backfill} earlier quiz{data.backfill>1?"zes are":" is"} not in your estimates yet.</p>
          <Button variant="outline" disabled={busy} onClick={replay}>Add earlier quizzes</Button></div>}
        <div className="flex flex-wrap gap-2"><Button className={primary} onClick={()=>go("today")}>Open today's plan</Button>
          <Button variant="outline" onClick={()=>go("practice")}>Practise</Button><Button variant="outline" onClick={()=>go("revision")}>Revision center</Button></div>
      </>}
    </section>
    {data && <section className={panel+" space-y-3"}>
      <h2 className="text-xl font-semibold">Strengths and weaknesses</h2>
      {!data.weakest.length && !data.strongest.length && <p className={muted}>A concept needs at least 3 graded answers before it is called weak or strong.</p>}
      {named(data.weakest).map(c=><div key={c.concept} className={inset+" space-y-2 text-sm"}><p className="font-semibold">{c.name} · {c.skill} <Badge tone="Weak">Weak</Badge></p><p>{c.advice}</p>
        <div className="flex flex-wrap gap-2"><Button size="sm" className={primary} onClick={()=>go("practice",{topic:c.skill,concept:c.concept})}>Practise</Button>
          <Button size="sm" variant="outline" onClick={()=>resources({topic:c.skill,concept:c.concept})}>Learning resources</Button></div></div>)}
      {!!data.strongest.length && <p className="text-sm"><Badge tone="Strong">Strong</Badge> {named(data.strongest).map(c=>`${c.name} (${percent(c.probability)})`).join(", ")}</p>}
    </section>}
    <LearningCoach path={path} ai={ai} go={go}/>
  </>;
}
