import {useState} from "react";
import {Button} from "@/components/ui/button";
import {api} from "../../lib/api";
import {LoadState,day,field,inset,message,muted,panel,percent,primary,useLoad,type Navigate,type ResourceRequest} from "./learningShared";

type Card={concept:string;skill:string;name:string;purpose:string;due:string;overdue:number;interval:number;streak:number;
  successes:number;lapses:number;probability:number;version:number;exercise:string};
type Queue={today:string;timezone:string;overdue:Card[];due:Card[];upcoming:Card[];
  completed:{name:string;skill:string;kind:string;quality:number|null;day:string;next:string;interval:number}[]};
const ratings=[[1,"Forgot"],[3,"Hard"],[4,"Good"],[5,"Easy"]] as const;
const kinds:Record<string,string>={assessed:"Quiz",manual:"Self-rated",postponed:"Postponed"};

export function RevisionCenter({path,go,resources}:{path:string;go:Navigate;resources:(r:ResourceRequest)=>void}) {
  const {data,error,setError,busy,setBusy,reload}=useLoad(()=>api.get<Queue>(path+"/revision"),path);
  const [notice,setNotice]=useState("");
  async function act(url:string,body:object,name:string) {
    setBusy(true);setError("");setNotice("");
    try {
      const next=await api.post<{due:string}>(url,body);
      setNotice(`${name} is next due on ${day(next.due)}.`);
      await reload();
    } catch(e) {setError(message(e))} finally {setBusy(false)}
  }
  const card=(c:Card,open:boolean)=><article key={c.concept} className={inset+" space-y-2 text-sm"}>
    <div className="flex flex-wrap items-baseline justify-between gap-2"><h4 className="font-semibold">{c.name} · {c.skill}</h4>
      <span className={muted}>{c.overdue?`${c.overdue} day${c.overdue>1?"s":""} overdue`:"Due "+day(c.due)}</span></div>
    <p className={muted}>Estimated knowledge {percent(c.probability)} · Interval {c.interval} day{c.interval>1?"s":""} · {c.successes} successful review{c.successes===1?"":"s"} · {c.lapses} lapse{c.lapses===1?"":"s"}</p>
    <details><summary className="cursor-pointer font-medium">Revision exercise</summary><p className="mt-1">{c.exercise}</p></details>
    <fieldset disabled={busy} className="space-y-2">
      <div className="flex flex-wrap gap-2">
        <Button size="sm" className={primary} onClick={()=>go("practice",{topic:c.skill,concept:c.concept,purpose:"revision"})}>Take a short quiz</Button>
        <Button size="sm" variant="outline" onClick={()=>resources({topic:c.skill,concept:c.concept})}>Learning resources</Button>
        <label className="flex items-center gap-2">Postpone<select className={field+" !mt-0 !w-auto !p-1.5"} value="" onChange={e=>act("/career/revision/postpone",{concept:c.concept,version:c.version,days:+e.target.value},c.name)}>
          <option value="" disabled>Choose</option>{[1,2,3,7,14].map(n=><option key={n} value={n}>{n} day{n>1?"s":""}</option>)}</select></label>
      </div>
      {open && <div className="flex flex-wrap items-center gap-2" role="group" aria-label={"Rate your recall of "+c.name}>Or rate your recall
        {ratings.map(([q,label])=><Button key={q} size="sm" variant="outline" onClick={()=>act("/career/revision/review",{concept:c.concept,version:c.version,quality:q},c.name)}>{label}</Button>)}</div>}
    </fieldset>
  </article>;
  const section=(title:string,items:Card[],empty:string,open:boolean)=><div className="space-y-3">
    <h3 className="font-semibold">{title} · {items.length}</h3>{items.length?items.map(c=>card(c,open)):<p className={muted}>{empty}</p>}</div>;
  return <section className={panel+" space-y-5"}>
    <h2 className="text-xl font-semibold">Revision center</h2>
    <LoadState error={error} loading={!data && busy && "Loading revisions..."} retry={reload}/>
    {notice && <p role="status" className="text-sm font-medium">{notice}</p>}
    {data && <>
      <p className={muted}>Intervals follow the SM-2 spaced repetition rule and stay short while an estimate is low. Self-ratings move the schedule only. Quiz answers also update your estimate. Days use {data.timezone}.</p>
      {!data.overdue.length && !data.due.length && !data.upcoming.length && <p>No revisions yet. Finish a quiz or an adaptive practice and its concepts will be scheduled here.</p>}
      {!!data.overdue.length && section("Overdue",data.overdue,"",true)}
      {section("Due today",data.due,"Nothing is due today.",true)}
      <details open={!data.overdue.length && !data.due.length}><summary className="cursor-pointer font-semibold">Upcoming · {data.upcoming.length}</summary>
        <div className="mt-3 space-y-3">{data.upcoming.map(c=>card(c,false))}</div></details>
      <details><summary className="cursor-pointer font-semibold">Completed and postponed · {data.completed.length}</summary>
        <ul className="mt-3 space-y-2 text-sm">{data.completed.map((r,i)=><li key={i}>{day(r.day)} · {r.name} · {kinds[r.kind]}{r.quality===null?"":` · Grade ${r.quality} of 5`} · Next {day(r.next)}</li>)}</ul></details>
    </>}
  </section>;
}
