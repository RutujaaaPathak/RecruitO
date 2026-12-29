import { apiDate } from "@/lib/datetime";
import {useEffect,useRef,useState} from "react";
import {Button} from "@/components/ui/button";
import {api} from "../../lib/api";
import {message as reason} from "./learningShared";

export type Focus={topic:string;task?:number};
type Item={kind:string;prompt:string;options:string[]|null;problem?:{
  input_format:string;output_format:string;constraints:string;sample_cases:{input:string;expected:string}[]
}};
type Quiz={id:number;items:Item[];difficulty:string;task:number|null;generated:number;general:boolean};
type Result={id:number;difficulty:string;date:string;score:number;weak:string[];change:number|null;
  general:boolean;sources:string[];review:{kind:string;prompt:string;given:string;correct:string;concept:string;
    explanation:string;analysis:string;score:number}[]};
type History={active:Quiz|null;mastery:number|null;suggested:string;history:Result[]};
const field="rounded-lg border bg-surface p-2 w-full";
const zero=["","","",""];

export function Knowledge({path,focus,close,graded,revise,readOnly}:{
  path:string;focus:Focus;close:()=>void;graded:()=>void;revise:(id:number)=>void;readOnly:boolean
}) {
  const dialog=useRef<HTMLDialogElement>(null);
  // The shared dark tokens only apply below a .dark element, so the dialog carries the class itself.
  const [dark]=useState(()=>document.documentElement.classList.contains("dark"));
  const [history,setHistory]=useState<History>();
  const [level,setLevel]=useState("Beginner");
  const [answers,setAnswers]=useState(zero);
  const [code,setCode]=useState("");
  const [language,setLanguage]=useState("python");
  const [samples,setSamples]=useState("");
  const [busy,setBusy]=useState("");
  const [error,setError]=useState("");
  const [quiz,setQuiz]=useState<Quiz>();
  const [detail,setDetail]=useState<Result>();
  const url=path+"/knowledge";
  const coding=quiz?.items.some(q=>q.problem);
  async function run(message:string,action:()=>Promise<void>) {
    setError("");setBusy(message);
    try {await action()} catch(e) {setError(reason(e))} finally {setBusy("")}
  }
  async function reload(submitted?:number) {
    const h=await api.get<History>(url+"?topic="+encodeURIComponent(focus.topic));
    setHistory(h);
    if(!submitted) setLevel(h.suggested);
    if(submitted) {
      setQuiz(undefined);
      setDetail(h.history.find(r=>r.id===submitted));
      setAnswers(zero);setCode("");setSamples("");
    }
  }
  useEffect(()=>{
    const node=dialog.current!;
    node.showModal();
    void run("Loading attempts",()=>reload());
    return ()=>node.close();
  },[]);
  function start() {
    void run("Preparing questions",async()=>{
      const next=history?.active??await api.post<Quiz>(url,{...focus,difficulty:level});
      setQuiz(next);setDetail(undefined);
      setHistory(h=>h&&{...h,active:next});
      dialog.current?.scrollTo(0,0);
    });
  }
  function sample() {
    if(!quiz) return;
    void run("Running samples",async()=>{
      const r=await api.post<{error:string;cases:{status:string;output:string;error:string}[]}>(
        "/career/knowledge/"+quiz.id+"/sample",{code,language});
      setSamples(r.error||r.cases.map((c,i)=>"Sample "+(i+1)+" / "+c.status+"\n"+c.output+" "+c.error).join("\n"));
    });
  }
  function submit() {
    if(!quiz) return;
    void run("Grading your answers",async()=>{
      await api.post("/career/knowledge/"+quiz.id+"/submit",{
        answers:answers.map(v=>v===""?null:Number(v)),language,code});
      graded();
      await reload(quiz.id);
      dialog.current?.scrollTo(0,0);
    });
  }
  function dismiss() {
    if(!busy && (!quiz || (!code && !answers.some(Boolean)) ||
      window.confirm("Leave this quiz? The questions stay saved, but unsent answers will be lost."))) close();
  }
  return <dialog ref={dialog} aria-labelledby="quiz-title" onCancel={e=>{e.preventDefault();dismiss()}}
    className={(dark?"dark ":"")+"m-auto w-[94vw] max-w-3xl max-h-[90dvh] rounded-xl border border-line bg-surface text-ink backdrop:bg-black/55"}>
    <header className="sticky top-0 z-10 bg-surface border-b p-4">
      <div className="flex items-center justify-between gap-2">
        <h2 id="quiz-title" className="font-semibold text-lg break-words min-w-0">{focus.topic} / Test Your Knowledge</h2>
        <Button variant="outline" disabled={!!busy} onClick={dismiss}>Close</Button>
      </div>
      {busy && <p role="status">{busy}...</p>}
      {error && <p role="alert">{error} {!history && <Button onClick={()=>run("Loading",()=>reload())}>Retry</Button>}</p>}
    </header>
    <div className="p-5 space-y-5 text-sm">
      {quiz ? <>
        <p>{quiz.difficulty} / {quiz.generated} AI questions / {quiz.items.length-quiz.generated} local questions.
          Each question is worth 25%. Blank answers score zero. Your answers are saved on submission.</p>
        {quiz.general && <p>General validation practice for a custom topic. Excluded from subject mastery.</p>}
        {quiz.items.map((q,i)=><fieldset key={i} className="space-y-3 border p-4 rounded-lg min-w-0" disabled={!!busy}>
          <legend className="font-semibold px-1">{i+1}. {q.kind}</legend>
          <p className="whitespace-pre-wrap break-words">{q.prompt}</p>
          {q.options?q.options.map((opt,j)=><label key={j} className="flex gap-3 items-start p-2 rounded-lg bg-sunken cursor-pointer">
            <input type="radio" name={"answer"+i} checked={answers[i]===String(j)}
              onChange={()=>setAnswers(old=>old.map((v,k)=>k===i?String(j):v))}/>
            <span className="break-words whitespace-pre-wrap min-w-0">{opt}</span>
          </label>):q.problem?<>
            <p>{q.problem.input_format} {q.problem.output_format} {q.problem.constraints}</p>
            {q.problem.sample_cases.map((s,j)=><pre className="whitespace-pre-wrap" key={j}>Input {s.input} / Expected {s.expected}</pre>)}
            <select aria-label="Code language" value={language} className={field} onChange={e=>{setLanguage(e.target.value);setSamples("")}}>
              <option value="python">Python</option><option value="java">Java (Main)</option><option value="cpp">C++</option>
            </select>
            <textarea className={field+" font-mono"} rows={10} aria-label="Program" spellCheck={false} maxLength={16000}
              value={code} onChange={e=>{setCode(e.target.value);setSamples("")}} placeholder="Read standard input and print your answer"/>
            <Button variant="outline" disabled={!code.trim()} onClick={sample}>Run samples</Button>
            {samples && <pre role="status" className="whitespace-pre-wrap break-words">{samples}</pre>}
          </>:<input className={field} inputMode="numeric" aria-label={q.kind+" answer"} placeholder="Enter an integer"
            value={answers[i]} onChange={e=>{const x=e.target.value;if(/^\d{0,10}$/.test(x))setAnswers(old=>old.map((v,k)=>k===i?x:v))}}/>}
        </fieldset>)}
        <Button onClick={submit} disabled={!!busy}>Submit quiz{coding?" and grade code":""}</Button>
      </>:history && <>
        <div className="bg-brand-tint text-ink rounded-lg p-4 space-y-1">
          <h3 className="font-semibold text-lg">Practice mastery {history.mastery===null?" / No evidence":history.mastery+" / 100"}</h3>
          <p>Average of up to five recent scores multiplied by difficulty weights. Beginner 70%, intermediate 85%, advanced 100%. Study completion does not change mastery.</p>
          <p>This is private practice evidence, not a professional credential.</p>
        </div>
        {!readOnly && <div className="flex flex-wrap gap-2 items-center">
          {history.active?<p>One open {history.active.difficulty} quiz for this topic.</p>:
            <select aria-label="Difficulty" className={field+" sm:max-w-48"} value={level} onChange={e=>setLevel(e.target.value)}>
              {["Beginner","Intermediate","Advanced"].map(l=><option key={l}>{l}</option>)}</select>}
          <Button disabled={!!busy} onClick={start}>{history.active?"Resume quiz":history.history.length?"Try again":"Start quiz"}</Button>
        </div>}
        {detail && <section className="space-y-3">
          <h3 className="text-xl font-semibold">{focus.topic} score {detail.score}%</h3>
          <p>{detail.general?"General practice only. ":""}{detail.weak.length?"Review next: "+detail.weak.join(", "):"All four items correct."}</p>
          <Button variant="outline" onClick={()=>revise(detail.id)}>Revision resources</Button>
          {detail.sources.length>0 && <p>Study references / {detail.sources.join(", ")}</p>}
          {detail.review.map((q,i)=><div className="rounded-lg border p-4 space-y-2" key={i}>
            <strong>{q.kind} / {q.score}% / {q.concept}</strong>
            <p className="whitespace-pre-wrap">{q.prompt}</p>
            <p>Your response / {q.given}</p>
            <p>{q.analysis}</p>
            <p className="whitespace-pre-wrap font-medium">Answer / {q.correct}</p>
            {q.correct!==q.explanation && <p>{q.explanation}</p>}
          </div>)}
        </section>}
        <h3 className="font-semibold">Attempt history</h3>
        {!history.history.length && <p>No submitted attempts yet.</p>}
        {history.history.map(h=><button key={h.id} className="block w-full rounded-lg bg-sunken p-3 text-left hover:underline"
          onClick={()=>{setDetail(h);dialog.current?.scrollTo(0,0)}}>
          {apiDate(h.date).toLocaleString()} / {h.difficulty} / {h.score}% {h.change!==null && (" / "+(h.change>0?"+":"")+h.change+" points")}
        </button>)}
      </>}
    </div>
  </dialog>
}
