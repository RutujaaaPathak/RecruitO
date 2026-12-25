import {useEffect,useRef,useState} from "react";
import {Button} from "@/components/ui/button";
import {api} from "../../lib/api";
import {Badge,LoadState,day,field,inset,message,muted,panel,percent,primary,useLoad,type PracticeRequest,type ResourceRequest} from "./learningShared";

type Question={position:number;prompt:string;options:string[]|null;kind:string;level:string;concept:string;reason:string;ai:boolean};
type Answered={position:number;prompt:string;given:string;expected:string;explanation:string;correct:boolean;level:string;
  concept:string;key:string;reason:string;repeat:boolean};
type Session={id:number;skill:string;purpose:string;deadline:string;now:string;maximum:number;finished:string|null;stop:string|null;
  report:{score:number|null;answered:number;skipped:number;concepts:{concept:string;name:string;correct:number;answers:number;before:number;after:number}[]}|null;
  question:Question|null;answers:Answered[]};
type Past={id:number;skill:string;purpose:string;concept:string|null;started:string;finished:string|null;stop:string|null;score:number|null;answers:number};
type Concepts=Record<string,{key:string;name:string;purpose:string}[]>;

function Player({initial,close,resources}:{initial:Session;close:()=>void;resources:(r:ResourceRequest)=>void}) {
  const [session,setSession]=useState(initial);
  const [value,setValue]=useState("");
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  // Compare with the server clock so a wrong device clock does not matter.
  const offset=useRef(Date.parse(initial.now)-Date.now());
  const [left,setLeft]=useState(0);
  const heading=useRef<HTMLHeadingElement>(null);
  const url="/career/practice/"+session.id;
  const q=session.question;
  const last=session.answers[session.answers.length-1];
  async function send(action:()=>Promise<Session>) {
    setBusy(true);setError("");
    try {setSession(await action());setValue("");heading.current?.focus()} catch(e) {setError(message(e))} finally {setBusy(false)}
  }
  const answer=(given:number|null)=>send(()=>api.post<Session>(url+"/answer",{position:q!.position,answer:given}));
  const end=()=>send(()=>api.post<Session>(url+"/end"));
  useEffect(()=>{
    if(session.finished) return;
    let sent=false;
    const tick=()=>{
      const rest=Math.max(0,Math.round((Date.parse(session.deadline)-Date.now()-offset.current)/1000));
      setLeft(rest);
      if(!rest && !sent) {sent=true;void end()}
    };
    tick();
    const timer=setInterval(tick,1000);
    return ()=>clearInterval(timer);
  },[session.id,session.finished]);
  const valid=q?.options?value!=="":/^-?\d{1,9}$/.test(value.trim());
  return <section className={panel+" space-y-4"}>
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h2 ref={heading} tabIndex={-1} className="text-xl font-semibold outline-none">{session.skill} {session.purpose==="revision"?"revision":"adaptive practice"}</h2>
      {!session.finished && <span className={muted} role="timer">{Math.floor(left/60)}:{String(left%60).padStart(2,"0")} left</span>}
    </div>
    {error && <div role="alert" className="rounded-lg border border-red-400 p-3 text-sm">{error} <Button size="sm" variant="outline" onClick={()=>send(()=>api.get<Session>(url))}>Refresh session</Button></div>}
    {last && !session.finished && <div role="status" className={inset+" space-y-1 text-sm"}>
      <p className="font-semibold">{last.correct?"Correct":"Incorrect"} · {last.concept}</p>
      {!last.correct && <p>Your answer · {last.given}. Expected · {last.expected}</p>}<p className={muted}>{last.explanation}</p>
    </div>}
    {q && <form className="space-y-4" onSubmit={e=>{e.preventDefault();if(valid) void answer(+value)}}>
      <p className={muted}>Question {q.position+1} of up to {session.maximum} · <Badge>{q.level}</Badge> · {q.concept}{q.ai?" · AI-written":""}</p>
      <p className={muted}>Why this question · {q.reason}</p>
      <fieldset disabled={busy} className="space-y-2"><legend className="mb-2 whitespace-pre-wrap font-medium">{q.prompt}</legend>
        {q.options?q.options.map((o,i)=><label key={i} className={inset+" flex cursor-pointer gap-3 text-sm"}>
          <input type="radio" name="answer" value={i} checked={value===String(i)} onChange={e=>setValue(e.target.value)}/><span>{o}</span>
        </label>):<label className="block text-sm font-medium">Whole number answer
          <input className={field+" max-w-48"} inputMode="numeric" autoComplete="off" value={value} onChange={e=>setValue(e.target.value)}/></label>}
        <div className="flex flex-wrap gap-2 pt-2">
          <Button type="submit" className={primary} disabled={!valid}>Submit answer</Button>
          <Button type="button" variant="outline" onClick={()=>answer(null)}>Skip question</Button>
          <Button type="button" variant="outline" onClick={end}>End session</Button>
        </div>
      </fieldset>
      <p className={muted}>Difficulty is a content label, not a calibrated score. Skipped questions lower the review grade but do not change your knowledge estimate.</p>
    </form>}
    {session.finished && <>
      <p>{session.stop}. {session.report?.score==null?"No questions were answered.":`Score ${session.report.score}% from ${session.answers.length} questions${session.report.skipped?`, ${session.report.skipped} skipped`:""}.`}</p>
      {!!session.report?.concepts.length && <div className="overflow-x-auto"><table className="w-full text-left text-sm">
        <caption className="sr-only">Knowledge estimate by concept</caption>
        <thead><tr className={muted}><th className="py-2 pr-3">Concept</th><th className="pr-3">Correct</th><th className="pr-3">Estimate before</th><th className="pr-3">After</th><th/></tr></thead>
        <tbody>{session.report.concepts.map(c=><tr key={c.concept} className="border-t border-slate-200 dark:border-white/10">
          <td className="py-2 pr-3">{c.name}</td><td className="pr-3">{c.correct} of {c.answers}</td><td className="pr-3">{percent(c.before)}</td><td className="pr-3 font-semibold">{percent(c.after)}</td>
          <td><Button size="sm" variant="outline" onClick={()=>resources({topic:session.skill,concept:c.concept})}>Resources</Button></td>
        </tr>)}</tbody></table></div>}
      {!!session.answers.length && <details><summary className="cursor-pointer font-medium">Review {session.answers.length} answers</summary>
        <div className="mt-2 space-y-2">{session.answers.map(a=><div key={a.position} className={inset+" space-y-1 text-sm"}>
          <p className="font-medium">{a.correct?"Correct":"Incorrect"} · {a.level} · {a.concept}</p><p className="whitespace-pre-wrap">{a.prompt}</p>
          <p>Your answer · {a.given}</p>{!a.correct && <p>Expected · {a.expected}</p>}<p className={muted}>{a.explanation}</p><p className={muted}>Chosen because · {a.reason}</p>
        </div>)}</div></details>}
      <Button className={primary} onClick={close}>Back to practice</Button>
    </>}
  </section>;
}

export function AdaptivePractice({path,topics,request,clear,resources}:{
  path:string;topics:string[];request?:PracticeRequest;clear:()=>void;resources:(r:ResourceRequest)=>void
}) {
  const {data,error,setError,busy:loading,reload}=useLoad(async()=>{
    const [concepts,past]=await Promise.all([api.get<Concepts>("/career/concepts"),api.get<Past[]>(path+"/practice")]);
    return {concepts,past};
  },path);
  const [topic,setTopic]=useState("");
  const [concept,setConcept]=useState("");
  const [minutes,setMinutes]=useState(15);
  const [session,setSession]=useState<Session>();
  // Kept apart from loading, so a finished load cannot re-enable the form while a session is opening.
  const [opening,setOpening]=useState(false);
  const busy=loading||opening;
  const choices=data?topics.filter(t=>data.concepts[t]):[];
  const chosen=topic||choices[0]||"";
  async function open(load:()=>Promise<Session>) {
    setOpening(true);setError("");
    try {setSession(await load())} catch(e) {setError(message(e))} finally {setOpening(false)}
  }
  const started=useRef<PracticeRequest>(undefined);
  useEffect(()=>{
    if(!request || started.current===request) return;
    started.current=request;
    setTopic(request.topic);setConcept(request.concept??"");
    void open(()=>api.post<Session>(path+"/practice",request)).then(clear);
  },[request]);
  if(session) return <Player key={session.id} initial={session} resources={resources} close={()=>{setSession(undefined);void reload()}}/>;
  return <section className={panel+" space-y-4"}>
    <h2 className="text-xl font-semibold">Adaptive practice</h2>
    <p className={muted}>Each answer updates your knowledge estimate and the next question. Two correct answers in a row raise the difficulty and two misses lower it. The fixed quizzes in My Roadmap still work as before.</p>
    <LoadState error={error} loading={opening?"Preparing questions...":!data && loading && "Loading practice..."} retry={reload}/>
    {data && <>
      {choices.length?<form className="grid items-end gap-3 text-sm font-medium sm:grid-cols-2" onSubmit={e=>{
        e.preventDefault();
        void open(()=>api.post<Session>(path+"/practice",{topic:chosen,minutes,...(concept?{concept}:{})}));
      }}>
        <label>Topic<select className={field} value={chosen} onChange={e=>{setTopic(e.target.value);setConcept("")}}>{choices.map(t=><option key={t}>{t}</option>)}</select></label>
        <label>Concept<select className={field} value={concept} onChange={e=>setConcept(e.target.value)}>
          <option value="">All concepts, chosen adaptively</option>{(data.concepts[chosen]??[]).map(c=><option key={c.key} value={c.key}>{c.name}</option>)}</select></label>
        <label>Time limit<select className={field} value={minutes} onChange={e=>setMinutes(+e.target.value)}>{[5,10,15,30,60].map(m=><option key={m} value={m}>{m} minutes</option>)}</select></label>
        <Button type="submit" className={primary} disabled={busy}>Start adaptive practice</Button>
      </form>:<p>No topic in this roadmap has tagged concepts. Use Test Your Knowledge in My Roadmap.</p>}
      <h3 className="font-semibold">Practice history</h3>
      {!data.past.length && <p className={muted}>No adaptive sessions yet.</p>}
      {data.past.map(p=><div key={p.id} className={inset+" flex flex-wrap items-center justify-between gap-3 text-sm"}>
        <div><p className="font-medium">{p.skill}{p.concept?" · "+p.concept:""}{p.purpose==="revision"?" · Revision":""}</p>
          <p className={muted}>{day(p.started)} · {p.answers} answered · {p.finished?(p.score===null?"No score":p.score+"%"):"In progress"}</p></div>
        <Button size="sm" variant="outline" disabled={busy} onClick={()=>open(()=>api.get<Session>("/career/practice/"+p.id))}>{p.finished?"View report":"Resume"}</Button>
      </div>)}
    </>}
  </section>;
}
