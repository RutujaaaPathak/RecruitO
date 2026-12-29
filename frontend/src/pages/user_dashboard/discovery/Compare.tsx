import {useEffect,useState} from "react";
import {Button} from "@/components/ui/button";
import {api} from "../../../lib/api";
import {ActionState,Badge,muted,panel,primary,quiet,root,useAction,type Actions,type Rule,type Job} from "./shared";

type Row={job:Job;score:number;cells:Record<string,{value:number|null;text:string;points:number}>;have:string[];gaps:string[];checks:Rule[];strongest:string[];preparation:{requirement:string;steps:string[]}[]};
type Result={jobs:Row[];criteria:Record<string,string>;weights:Record<string,number>;explanation:string;unknown:string|null};
const levels=["Ignore","Very low","Low","Medium","High","Very high"];

export function Compare({actions}:{actions:Actions}) {
  const {picked,pick}=actions;
  const [data,setData]=useState<Result>(),[weights,setWeights]=useState<Record<string,number>>();
  const action=useAction();
  const run=(w?:Record<string,number>)=>void action.run("Comparing",async()=>{const r=await api.post<Result>(root+"/compare",{jobs:picked,...(w?{weights:w}:{})});setData(r);setWeights(r.weights)});
  const key=picked.join();
  useEffect(()=>{if(picked.length>1) run(weights);else setData(undefined)},[key]);     // eslint-disable-line react-hooks/exhaustive-deps
  if(picked.length<2) return <p className={panel}>Tick Compare on two to four jobs, then come back here.{picked.length===1&&" One job is chosen."}</p>;
  const cell="min-w-44 border-t border-line p-2 align-top";
  return <div className="space-y-4"><ActionState {...action}/>{data&&weights&&<><section className={panel+" space-y-3"}><p className="font-medium">{data.explanation}</p>{data.unknown&&<p className={muted}>{data.unknown}</p>}
      <details open><summary className="cursor-pointer text-sm font-medium">What matters to you</summary><div className="mt-2 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">{Object.entries(data.criteria).map(([k,label])=><label key={k} className="text-sm">{label}: <span className="font-medium">{levels[weights[k]]}</span><input type="range" min={0} max={5} step={1} aria-label={"Weight of "+label} aria-valuetext={levels[weights[k]]} className="block w-full accent-brand" value={weights[k]} onChange={e=>setWeights({...weights,[k]:Number(e.target.value)})}/></label>)}</div>
        <Button className={primary+" mt-3"} disabled={!!action.busy||!Object.values(weights).some(Boolean)} onClick={()=>run(weights)}>Update comparison</Button></details></section>
    <section className={panel+" overflow-x-auto"} tabIndex={0} aria-label="Comparison table"><table className="w-full text-left text-sm"><thead><tr><th className="p-2">Criterion</th>{data.jobs.map(r=><th key={r.job.id} className="min-w-44 p-2 align-top"><p>{r.job.title}</p><p className={muted+" font-normal"}>{r.job.company}</p></th>)}</tr></thead><tbody>
        <tr><th className={cell}>Score with your weights</th>{data.jobs.map(r=><td key={r.job.id} className={cell}><span className="text-lg font-semibold">{r.score}</span> of 100<p className={muted}>Strongest: {r.strongest.join(", ")||"none"}</p></td>)}</tr>
        {Object.entries(data.criteria).map(([k,label])=><tr key={k}><th className={cell}>{label}</th>{data.jobs.map(r=><td key={r.job.id} className={cell}>{r.cells[k].text}<p className={muted}>{r.cells[k].points} points{r.cells[k].value===null&&", counted as unknown"}</p></td>)}</tr>)}
        <tr><th className={cell}>Skills you have shown</th>{data.jobs.map(r=><td key={r.job.id} className={cell}>{r.have.join(", ")||"None recognized"}</td>)}</tr><tr><th className={cell}>Skill gaps</th>{data.jobs.map(r=><td key={r.job.id} className={cell}>{r.gaps.join(", ")||"None recognized"}</td>)}</tr>
        <tr><th className={cell}>Eligibility notes</th>{data.jobs.map(r=><td key={r.job.id} className={cell}>{r.checks.length?r.checks.map(c=><p key={c.rule}>{c.text}</p>):"No rule stated"}</td>)}</tr>
        <tr><th className={cell}>First preparation steps</th>{data.jobs.map(r=><td key={r.job.id} className={cell}>{r.preparation.length?<ul className="list-disc pl-4">{r.preparation.slice(0,3).map(p=><li key={p.requirement}>{p.requirement}: {p.steps[0]}</li>)}</ul>:"Nothing recognized"}</td>)}</tr>
        <tr><td className={cell}/>{data.jobs.map(r=><td key={r.job.id} className={cell}><div className="flex flex-wrap gap-2"><Button size="sm" variant="outline" className={quiet} onClick={()=>actions.open(r.job.id)}>Details</Button>{r.job.applied?<Badge tone="Strong">Applied</Badge>:r.job.state==="open"&&<Button size="sm" className={primary} onClick={()=>actions.apply(r.job)}>Apply Now</Button>}<Button size="sm" variant="outline" className={quiet} aria-label={"Remove "+r.job.title+" from comparison"} onClick={()=>pick(r.job.id)}>Remove</Button></div></td>)}</tr></tbody></table></section></>}</div>;
}
