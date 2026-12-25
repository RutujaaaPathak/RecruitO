import {useState} from "react";
import {CheckCircle2,Circle} from "lucide-react";
import {Button} from "@/components/ui/button";
import {api} from "../../lib/api";
import {Badge,LoadState,Meter,day,field,inset,message,muted,panel,primary,useLoad,type Navigate,type ResourceRequest} from "./learningShared";

type Item={kind:string;key:string;minutes:number;title:string;detail:string;reason:string;done:boolean;
  topic?:string;concept?:string;task?:number};
type Today={day:string;minutes:number;rest:boolean;items:Item[];notes:string[];plan:number;planned:number;finished:number};
export type Mistake={concept:string;name:string;skill:string;level:string;prompt:string;given:string;expected:string;explanation:string};
const labels:Record<string,string>={revision:"Revision",foundation:"Prerequisite",learning:"New learning",exercise:"Exercise",
  practice:"Practice",assessment:"Assessment",mistakes:"Mistakes"};

export function MistakeList({items}:{items:Mistake[]}) {
  return <div className="space-y-2">{items.map((m,i)=><details key={i} className={inset+" text-sm"}>
    <summary className="cursor-pointer font-medium">{m.name} · {m.level} · {m.prompt}</summary>
    <p className="mt-2">Your answer · {m.given}</p><p>Expected · {m.expected}</p><p className={muted}>{m.explanation}</p>
  </details>)}</div>;
}

export function TodayPlan({path,go,resources,changed}:{
  path:string;go:Navigate;resources:(r:ResourceRequest)=>void;changed:()=>void
}) {
  const {data,setData,error,setError,busy,setBusy,reload}=useLoad(()=>api.post<Today>(path+"/today",{}),path);
  const [minutes,setMinutes]=useState("");
  const [mistakes,setMistakes]=useState<Mistake[]>();
  async function act(fn:()=>Promise<void>) {
    setBusy(true);setError("");
    try {await fn()} catch(e) {setError(message(e))} finally {setBusy(false)}
  }
  const rebuild=()=>act(async()=>{
    setData(await api.post<Today>(path+"/today",{rebuild:true,...(minutes?{minutes:+minutes}:{})}));
  });
  const finish=(item:Item)=>act(async()=>{
    await api.patch(`${path}/plans/${data!.plan}/tasks/${item.task}`,{status:"completed"});
    setData(await api.post<Today>(path+"/today",{}));
    changed();
  });
  function actions(i:Item) {
    if(i.kind==="mistakes") return <>
      <Button size="sm" variant="outline" onClick={()=>act(async()=>setMistakes(await api.get<Mistake[]>(path+"/mistakes")))}>Show mistakes</Button>
      <Button size="sm" variant="outline" onClick={()=>act(async()=>setData(await api.patch<Today>(path+"/today/mistakes",{done:!i.done})))}>{i.done?"Mark not done":"Mark done"}</Button>
    </>;
    if(i.task) return <>
      <Button size="sm" variant="outline" onClick={()=>resources({topic:i.topic!,task:i.task})}>Learning resources</Button>
      {!i.done && <Button size="sm" className={primary} onClick={()=>finish(i)}>Mark session complete</Button>}
    </>;
    if(i.kind==="assessment") return !i.done && <Button size="sm" className={primary} onClick={()=>go("practice",{topic:i.topic!})}>Start adaptive check</Button>;
    return <>
      {!i.done && <Button size="sm" className={primary} onClick={()=>go("practice",{topic:i.topic!,concept:i.concept,purpose:i.kind==="revision"?"revision":"adaptive"})}>Start quiz</Button>}
      <Button size="sm" variant="outline" onClick={()=>resources({topic:i.topic!,concept:i.concept})}>Learning resources</Button>
    </>;
  }
  return <section className={panel+" space-y-4"}>
    <h2 className="text-xl font-semibold">Today's study plan</h2>
    <LoadState error={error} loading={!data && busy && "Planning your day..."} retry={reload}/>
    {data && <>
      <p className={muted}>{day(data.day)} · {data.planned} of {data.minutes} minutes planned · {data.finished} minutes done</p>
      {data.planned>0 && <Meter value={data.finished/data.planned} label="Today's completed minutes"/>}
      <div className="flex flex-wrap items-end gap-3">
        <label className="text-sm font-medium">Minutes available today
          <input className={field+" w-32"} type="number" min={15} max={720} step={5} placeholder={String(data.minutes)} value={minutes} onChange={e=>setMinutes(e.target.value)}/>
        </label>
        <Button variant="outline" disabled={busy} onClick={rebuild}>Rebuild plan</Button>
      </div>
      <p className={muted}>Finished items stay when you rebuild. Your roadmap is not changed.</p>
      {!data.items.length && <p>{data.rest?"Enjoy the break. Set your minutes above to study anyway.":"Nothing is due today. Set your minutes above or open Adaptive Practice."}</p>}
      <ol className="space-y-3">{data.items.map(i=><li key={i.key} className={inset+" space-y-2 text-sm"}>
        <div className="flex flex-wrap items-center gap-2">
          {i.done?<CheckCircle2 size={18} className="text-emerald-600 dark:text-emerald-400" aria-hidden/>:<Circle size={18} className="text-slate-400" aria-hidden/>}
          <h3 className="font-semibold">{i.title}</h3><Badge>{labels[i.kind]}</Badge><span className={muted}>{i.minutes} min{i.done?" · Done":""}</span>
        </div>
        <p>{i.detail}</p><p className={muted}>Why · {i.reason}</p>
        <fieldset disabled={busy} className="flex flex-wrap gap-2">{actions(i)}</fieldset>
        {i.kind==="mistakes" && mistakes && <MistakeList items={mistakes}/>}
      </li>)}</ol>
      {data.notes.map(n=><p key={n} className={muted}>{n}</p>)}
    </>}
  </section>;
}
