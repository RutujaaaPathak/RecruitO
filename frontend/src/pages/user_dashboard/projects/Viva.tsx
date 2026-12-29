import {useState,type FormEvent} from "react";
import {Button} from "@/components/ui/button";
import {api} from "../../../lib/api";
import {ActionState,Badge,LoadState,day,field,get,inset,lines,muted,panel,primary,useAction,useLoad,type Project} from "./shared";

type Criterion={key:string;label:string;state:string;reason:string};
type Question={position:number;category:string;topic:string;question:string;followup:boolean;source:{name:string;path:string|null;start:number;end:number;note:string}|null;answer?:string;
  evaluation?:{score:number|null;criteria:Criterion[];covered:string[];missing:string[];conflicts:string[];method:string;coach:string|null}};
type VivaData={id:number;number:number;status:string;grounded:number;total:number;asked:number;questions:Question[];report:{score:number|null;checked:number;answered:number;notice:string;exercises:string[];
  strengths:{topic:string;score:number}[];weaknesses:{topic:string;score:number;missing:string[]}[];misconceptions:{question:string;claim:string}[];revise:{name:string;skill:string;because:string}[];
  criteria:{label:string;shown:number;partly:number;missing:number;unassessed:number}[]}|null};
const tone:Record<string,string>={Shown:"Strong","Partly shown":"Developing","Not shown":"Weak"};

export function Viva({project,go}:{project:Project;go:(tab:string)=>void}) {
  const base=`/projects/${project.id}/vivas`;
  const past=useLoad(()=>api.get<{id:number;number:number;status:string;created:string;score:number|null}[]>(base),base);
  const [chosen,setChosen]=useState<number>();
  const id=chosen??past.data?.[0]?.id;
  const {data,setData,error,reload}=useLoad(()=>id?get<VivaData>(`/${project.id}/vivas/${id}`):Promise.resolve(undefined),`${base}/${id}`);
  const action=useAction();
  const ready=["active","completed"].includes(project.status);
  const start=()=>action.run("Preparing questions from your project",async()=>{const v=await api.post<VivaData>(base);setChosen(v.id);await past.reload()});
  const last=data?.questions[data.questions.length-1];
  const send=(e:FormEvent<HTMLFormElement>)=>{e.preventDefault();const form=e.currentTarget,text=String(new FormData(form).get("answer")).trim();
    if(!text&&!window.confirm("Submit without an answer? It counts as not shown.")) return;
    void action.run("Checking your answer",async()=>{const v=await api.post<VivaData>(`${base}/${id}/answers`,{position:last!.position,answer:text});setData(v);form.reset();if(v.status!=="active") await past.reload()})};
  return <div className="space-y-4">
    <section className={panel+" space-y-3"}><h2 className="text-lg font-semibold">Technical viva</h2><p className={muted}>Eight questions about your own project, with short follow-ups where something is missing. Marks compare your answer with reviewed reference points on this server. Style, accent and personality are not judged.</p>
      <ActionState {...action}/>{!ready?<p className="text-sm">Start the project first.</p>:data?.status!=="active"&&past.data&&<Button className={primary} disabled={!!action.busy} onClick={start}>{past.data.length?"Take another viva":"Start viva"}</Button>}
      {!!past.data?.length&&past.data.length>1&&<label className="block text-sm">Viva history<select className={field+" sm:max-w-md"} value={id} disabled={!!action.busy} onChange={e=>setChosen(+e.target.value)}>{past.data.map(v=><option key={v.id} value={v.id}>Viva {v.number} · {day(v.created)} · {v.status==="active"?"In progress":v.score===null||v.score===undefined?"No mark":`${v.score} of 10`}</option>)}</select></label>}</section>
    <LoadState error={past.error||error} loading={!past.data&&"Loading vivas…"} retry={()=>{void past.reload();void reload()}}/>
    {data?.status==="active"&&last&&<section className={panel+" space-y-3"}>
      <div className="flex flex-wrap items-center gap-2"><p className="font-semibold">Question {data.asked} of {data.total}</p><Badge>{last.category}</Badge>{last.followup&&<Badge tone="Developing">Follow-up</Badge>}</div>
      <p className="text-lg">{last.question}</p>{last.source?.path&&<p className={muted}>Based on {last.source.path}{lines(last.source)}. {last.source.note}</p>}{!data.grounded&&<p className={muted}>No code evidence is available, so questions follow your project plan.</p>}
      <form key={last.position} onSubmit={send} className="space-y-3"><label className="block text-sm">Your answer<textarea name="answer" rows={6} maxLength={6000} className={field}/></label><div className="flex flex-wrap gap-2"><Button type="submit" className={primary} disabled={!!action.busy}>Submit answer</Button>
        <Button type="button" variant="outline" disabled={!!action.busy} onClick={()=>{if(window.confirm("End this viva now? Answered questions are kept.")) void action.run("Finishing",async()=>{setData(await api.post<VivaData>(`${base}/${id}/finish`));await past.reload()})}}>End viva</Button></div></form></section>}
    {data?.report&&<Report data={data} go={go}/>}
    {!!data?.questions.some(q=>q.evaluation)&&<section className={panel+" space-y-2"}><h2 className="font-semibold">Answers and feedback</h2>{data.questions.filter(q=>q.evaluation).map(q=><details key={q.position} className={inset+" text-sm"} open={data.status==="active"&&q.position===last!.position-1}><summary className="cursor-pointer font-medium">{q.question} {q.evaluation!.score!==null&&<Badge>{q.evaluation!.score} of 10</Badge>}</summary>
      <p className="mt-2 whitespace-pre-wrap">{q.answer||"No answer"}</p><ul className="mt-2 space-y-1">{q.evaluation!.criteria.map(c=><li key={c.key}><Badge tone={tone[c.state]}>{c.state}</Badge> <strong>{c.label}</strong>: {c.reason}</li>)}</ul>
      {q.evaluation!.missing.length>0&&<div className="mt-2"><p className="font-medium">Points to include</p><ul className="list-disc pl-5">{q.evaluation!.missing.map(m=><li key={m}>{m}</li>)}</ul></div>}{q.evaluation!.coach&&<p className="mt-2"><strong>AI comment:</strong> {q.evaluation!.coach}</p>}<p className={muted+" mt-2"}>{q.evaluation!.method}</p></details>)}</section>}
  </div>;
}

function Report({data,go}:{data:VivaData;go:(tab:string)=>void}) {
  const r=data.report!;
  return <section className={panel+" space-y-3 text-sm"}><h2 className="text-lg font-semibold">Viva {data.number} report</h2><p>{r.score===null?"No question with reference points was answered, so there is no mark.":`Average ${r.score} of 10 over ${r.checked} marked question${r.checked===1?"":"s"}.`} {r.answered} answered.</p>
    <div className="grid gap-4 sm:grid-cols-2"><div><h3 className="font-semibold">Strengths</h3>{r.strengths.length?<ul className="list-disc pl-5">{r.strengths.map(s=><li key={s.topic}>{s.topic} ({s.score})</li>)}</ul>:<p>None established yet.</p>}</div>
      <div><h3 className="font-semibold">To improve</h3>{r.weaknesses.length?<ul className="list-disc pl-5">{r.weaknesses.map(w=><li key={w.topic}>{w.topic} ({w.score})</li>)}</ul>:<p>No weak topic found.</p>}</div></div>
    {r.misconceptions.length>0&&<div><h3 className="font-semibold">Check these statements</h3><ul className="list-disc pl-5">{r.misconceptions.map((m,i)=><li key={i}>Your answer may contradict: {m.claim}</li>)}</ul></div>}
    <div className="overflow-x-auto"><table className="w-full text-left"><thead><tr>{["Criterion","Shown","Partly","Not shown","Not assessed"].map(h=><th key={h} className="p-1 font-medium">{h}</th>)}</tr></thead><tbody>{r.criteria.map(c=><tr key={c.label} className="border-t border-line"><td className="p-1">{c.label}</td><td className="p-1">{c.shown}</td><td className="p-1">{c.partly}</td><td className="p-1">{c.missing}</td><td className="p-1">{c.unassessed}</td></tr>)}</tbody></table></div>
    <div><h3 className="font-semibold">Practice</h3><ul className="list-disc pl-5">{r.exercises.map(e=><li key={e}>{e}</li>)}</ul></div>
    {r.revise.length>0&&<div><h3 className="font-semibold">Suggested revision</h3><ul className="list-disc pl-5">{r.revise.map(x=><li key={x.name}>{x.name} · {x.skill}</li>)}</ul><Button className="mt-2" variant="outline" onClick={()=>go("mentor")}>Decide on revision suggestions</Button></div>}<p className={muted}>{r.notice}</p></section>;
}
