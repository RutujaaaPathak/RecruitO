import {useEffect,useRef,useState} from "react";
import {Button} from "@/components/ui/button";
import {api} from "../../lib/api";
import {LoadState,day,hours,inset,message,muted,panel,primary,useLoad} from "./learningShared";

type Signal={kind:string;topic:string|null;message:string};
type Proposal={id:number;status:string;created:string;decided:string|null;signals:Signal[];summary:{
  changes:{topic:string;before:number;after:number;completed:number;moved:number;reasons:string[]}[];
  finish:{before:string;after:string};remaining:{before:number;after:number};completed:number;target:string;
  feasibility:{shortfall:number;realistic:string;hours:number|null}|null;next:{topic:string;day:string;minutes:number}[]}};
type Status={signals:Signal[];recommended:boolean;dismissed:boolean;proposal:Proposal|null;history:Proposal[]};

export function RoadmapChanges({path,version,applied}:{path:string;version:string;applied:()=>void}) {
  const {data:fresh,error,setError,busy,setBusy,reload}=useLoad(()=>api.get<Status>(path+"/changes"),path+version);
  // Marking a session done checks again. Keep the last answer on screen until the new one is here.
  const last=useRef(fresh);
  if(fresh) last.current=fresh;
  const data=fresh??last.current;
  const [preview,setPreview]=useState<Proposal>();
  const [notice,setNotice]=useState("");
  // New progress makes an open preview outdated.
  useEffect(()=>setPreview(undefined),[version]);
  const shown=preview??data?.proposal??undefined;
  async function act(fn:()=>Promise<void>) {
    setBusy(true);setError("");
    try {await fn()} catch(e) {setPreview(undefined);setError(message(e))} finally {setBusy(false)}
  }
  const decide=(accept:boolean)=>act(async()=>{
    await api.post(`${path}/changes/${shown!.id}`,{accept});
    setPreview(undefined);
    setNotice(accept?"Your roadmap was updated. The earlier version is in Roadmap history.":"Kept your current roadmap.");
    if(accept) applied(); else await reload();
  });
  const scope=data?.signals.some(s=>s.kind==="scope");
  if(data && !data.signals.length && !data.history.length && !shown && !notice && !error)
    return <p className={muted}>Your roadmap matches your progress. Changes are suggested here when you miss days, take quizzes or edit your goal.</p>;
  return <section className={panel+" space-y-3"} aria-label="Roadmap changes">
    <h2 className="text-[15px] font-semibold tracking-normal">Roadmap changes</h2>
    <LoadState error={error} loading={!data && busy && "Checking your progress..."} retry={reload}/>
    {notice && <p role="status" className="text-sm font-medium">{notice}</p>}
    {data && <>
      {!data.signals.length && <p className={muted}>Your roadmap matches your progress. Changes are suggested here when you miss days, take quizzes or edit your goal.</p>}
      {!!data.signals.length && !shown && <>
        <p className="text-sm">{data.dismissed?"You declined these suggestions. They will return if something new happens.":"Your plan may need an update. Nothing changes until you accept it."}</p>
        <ul className="list-disc space-y-1 pl-5 text-sm">{data.signals.map((s,i)=><li key={i}>{s.message}</li>)}</ul>
        {!scope && <Button variant="outline" disabled={busy} onClick={()=>act(async()=>{setNotice("");setPreview(await api.post<Proposal>(path+"/changes"))})}>Preview changes</Button>}
      </>}
      {shown && <div className={inset+" space-y-3 text-sm"}>
        <h3 className="font-semibold">Preview · Not applied yet</h3>
        <p>Planned finish moves from {day(shown.summary.finish.before)} to {day(shown.summary.finish.after)}. Remaining work changes from {hours(shown.summary.remaining.before)} to {hours(shown.summary.remaining.after)}. {hours(shown.summary.completed)} of completed work is kept.</p>
        {shown.summary.feasibility && <p className="rounded-lg border border-warn/25 bg-warn-tint p-3 text-warn">
          The target of {day(shown.summary.target)} is short by {hours(shown.summary.feasibility.shortfall)}. Aim for {day(shown.summary.feasibility.realistic)}
          {shown.summary.feasibility.hours?`, or study about ${shown.summary.feasibility.hours} h on each study day`:""}. Lessons are not compressed to fit.</p>}
        {!!shown.summary.changes.length && <ul className="space-y-2">{shown.summary.changes.map(c=><li key={c.topic}>
          <strong>{c.topic}</strong> · {c.before===c.after?hours(c.after)+" remaining":`${hours(c.before)} to ${hours(c.after)} remaining`}{c.moved>0?` · moves ${c.moved} place${c.moved>1?"s":""} earlier`:""}
          {c.reasons.map(r=><p key={r} className={muted}>{r}</p>)}</li>)}</ul>}
        {!!shown.summary.next.length && <p>Next up · {shown.summary.next.map(n=>`${n.topic} on ${day(n.day)}`).join(", ")}</p>}
        <div className="flex flex-wrap gap-2"><Button className={primary} disabled={busy} onClick={()=>decide(true)}>Accept changes</Button>
          <Button variant="outline" disabled={busy} onClick={()=>decide(false)}>Keep current roadmap</Button></div>
      </div>}
      {!!data.history.length && <details className="text-sm"><summary className="cursor-pointer font-medium">Change history · {data.history.length}</summary>
        <ul className="mt-2 space-y-2">{data.history.map(h=><li key={h.id}>{day(h.decided??h.created)} · {h.status} · {h.signals.map(s=>s.message).join(" ")}</li>)}</ul></details>}
    </>}
  </section>;
}
