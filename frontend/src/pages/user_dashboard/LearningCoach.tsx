import {useState} from "react";
import {Button} from "@/components/ui/button";
import {api} from "../../lib/api";
import {field,inset,message,muted,panel,primary,type Navigate} from "./learningShared";

type Reply={facts:string[];actions:{kind:string;label:string;topic?:string;concept?:string}[];
  resources:{title:string;url:string;kind:string;minutes:number}[];explanation:string|null;notice:string|null};
const examples=["What should I study today?","Why am I struggling?","Which topics should I revise before my interview?","Am I improving?","Can I complete my roadmap before my deadline?"];

export function LearningCoach({path,ai,go}:{path:string;ai:boolean;go:Navigate}) {
  const [question,setQuestion]=useState("");
  const [explain,setExplain]=useState(ai);
  const [reply,setReply]=useState<Reply>();
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  async function ask(text:string) {
    if(text.trim().length<2) return;
    setQuestion(text);setBusy(true);setError("");setReply(undefined);
    try {setReply(await api.post<Reply>(path+"/coach",{question:text.trim(),explain:ai&&explain}))}
    catch(e) {setError(message(e))} finally {setBusy(false)}
  }
  function follow(a:Reply["actions"][number]) {
    if(a.topic) go("practice",{topic:a.topic,concept:a.concept});
    else go(({today:"today",revision:"revision",analytics:"analytics",replan:"roadmap"} as const)[a.kind as "today"]??"overview");
  }
  return <section className={panel+" space-y-3"}>
    <h2 className="text-xl font-semibold">Learning coach</h2>
    <p className={muted}>Answers come from your recorded practice and schedule. {ai?"AI may reword the computed facts, never your question.":"AI wording is off for this goal."}</p>
    <form className="flex flex-wrap items-end gap-2" onSubmit={e=>{e.preventDefault();void ask(question)}}>
      <label className="min-w-0 flex-1 basis-60 text-sm font-medium">Ask about your learning<input className={field} maxLength={500} value={question} onChange={e=>setQuestion(e.target.value)}/></label>
      <Button type="submit" className={primary} disabled={busy||question.trim().length<2}>Ask</Button>
    </form>
    <div className="flex flex-wrap gap-2">{examples.map(q=><Button key={q} size="sm" variant="outline" className="h-auto whitespace-normal py-1.5 text-left" disabled={busy} onClick={()=>ask(q)}>{q}</Button>)}</div>
    {ai && <label className="block text-sm"><input type="checkbox" checked={explain} onChange={()=>setExplain(!explain)}/> Add an AI explanation</label>}
    {busy && <p role="status" className={muted}>Checking your records...</p>}
    {error && <div role="alert" className="rounded-lg border border-red-400 p-3 text-sm">{error} <Button size="sm" variant="outline" onClick={()=>ask(question)}>Retry</Button></div>}
    {reply && <div className={inset+" space-y-3 text-sm"} aria-live="polite">
      {reply.explanation && <p>{reply.explanation}</p>}
      <ul className="list-disc space-y-1 pl-5">{reply.facts.map((f,i)=><li key={i}>{f}</li>)}</ul>
      {reply.notice && <p className={muted}>{reply.notice}</p>}
      {reply.resources.map(r=><p key={r.url}>{r.url.startsWith("https://")?<a className="underline underline-offset-4" href={r.url} target="_blank" rel="noopener noreferrer">{r.title}</a>:r.title} · {r.kind} · Suggested study time {r.minutes} min</p>)}
      <div className="flex flex-wrap gap-2">{reply.actions.map(a=><Button key={a.label} size="sm" variant="outline" onClick={()=>follow(a)}>{a.label}</Button>)}</div>
    </div>}
  </section>;
}
