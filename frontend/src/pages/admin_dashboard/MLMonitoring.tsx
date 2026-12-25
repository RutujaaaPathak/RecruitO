// RecruitO ranking monitoring
import { useState } from "react";
import { RefreshCw } from "lucide-react";
import { RequestState } from "./AdminData";
import { SignalPanel, useMonitoring, type Signals } from "./MLSignals";
import { button, field, panel } from "./adminRequests";

type Value = number | null;
type Stats = Record<string, Value> & { stable: boolean | null };
type Gap = {gap: Value; ratio: Value; worst: Value; jobs: Value};
type Audit = {changed: Value; axes: Record<string,{k:Value; metrics: Record<string,Gap>}>};
type Run = {
  id: string; at: string; timestamp: string; source: string;
  current_schema: boolean; tie_aware: boolean;
  counts: Record<string,number>;
  results: Record<string,Record<string,Stats>>;
  models: Record<string,{version:string|null; status:string}>;
  fairness: Record<string,Record<string,Audit>>;
};
export type Dashboard = {
  signals:Signals;
  active:{model:string; status:string; version:string};
  usage:{runs:number;rows:number;last:string|null};
  reports: Run[]; skipped:number; limited:boolean;
};
const labels: Record<string,string> = {
  logistic:"Logistic regression",lightgbm:"LightGBM",lambdamart:"LambdaMART",
  ndcg5:"NDCG@5",ndcg10:"NDCG@10",precision5:"Precision@5",recall10:"Recall@10",mrr:"MRR",
  control:"Matched profiles",identity:"Age and gender",contact:"Contact details",format:"Text formatting",
  missing:"Missing evidence",heldout:"Held-out groups",cohorts:"Audit groups",
  intersection:"Age × gender",age:"Age",gender:"Gender",
  top_k:"Top-k inclusion",coverage:"Coverage",tpr:"True positive rate",fpr:"False positive rate",exposure:"Exposure",
};
const title = (v:string) => labels[v] ?? v;
const num = (v:Value,n=3) => v == null ? "—" : v.toFixed(n);
const date = (run:Run) => new Date(run.at).toLocaleString();
const sub = "text-xs text-slate-400";
const row = "border-b border-white/5 last:border-0";
const select = (name:string, values:string[], selected:string, change:(s:string)=>void) =>
  <select aria-label={name} className={field+" max-w-full"} value={selected} onChange={e=>change(e.target.value)}>
    {values.map(v=><option key={v} value={v}>{title(v)}</option>)}
  </select>;

function Fairness({run}:{run:Run}) {
  const [method,setMethod] = useState("ATS");
  const [scenario,setScenario] = useState("identity");
  const [axis,setAxis] = useState("intersection");
  const methods = Object.keys(run.fairness);
  const model = methods.includes(method) ? method : methods[0];
  const scenarios = Object.keys(run.fairness[model] ?? {});
  const current = scenarios.includes(scenario) ? scenario : scenarios[0];
  const item = run.fairness[model]?.[current];
  const axes = Object.keys(item?.axes ?? {});
  const group = axes.includes(axis) ? axis : axes[0];
  const view = item?.axes[group];
  return <section className={panel}>
    <h2 className="text-lg font-semibold">Fairness audit</h2>
    {!view ? <p className="mt-3 text-sm text-slate-400">No group audit in this report. Fairness is unassessed.</p> : <>
      <div className="my-4 flex flex-wrap gap-2">
        {select("Audit model",methods,model,setMethod)}
        {select("Scenario",scenarios,current,setScenario)}
        {select("Comparison",axes,group,setAxis)}
      </div>
      <p className="mb-4 text-sm text-slate-300">Top {view.k ?? "k"} review cutoff · {item.changed!=null &&
        <span>{item.changed} {current==="missing" ? "profiles without scores" : "scores changed"} of {run.counts.test} · </span>}
        {current==="missing" ? "Deliberate stress test. Follow up on missing evidence manually." :
        "Compare exposure and inclusion across groups within the same jobs."}</p>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[520px] text-right text-sm tabular-nums">
          <thead className={sub}><tr><th className="text-left">Measure</th><th>Gap</th><th>Worst job gap</th><th>Low / high</th><th>Jobs</th></tr></thead>
          <tbody>{Object.entries(view.metrics).map(([key,m])=>
            <tr key={key} className={row}>
              <td className="py-3 text-left">{title(key)}</td>
              {m.gap==null ? <td colSpan={3} className="text-amber-300">Insufficient evidence</td> :
                <><td className={m.gap>1e-10?"text-amber-300":""}>{num(m.gap,4)}</td>
                <td className={(m.worst??0)>1e-10?"text-amber-300":""}>{num(m.worst,4)}</td>
                <td>{num(m.ratio)}</td></>}
              <td>{m.jobs??"—"}</td>
            </tr>)}</tbody>
        </table>
      </div>
      <p className={sub+" mt-4"}>Gap is the difference between highest and lowest group averages, on a 0–1 scale. Amber marks a difference to investigate. A dash means unavailable or undefined. Zero observed gap cannot establish fairness.</p>
    </>}
  </section>;
}

function Experiment({run}:{run:Run}) {
  const [split,setSplit] = useState("test");
  const [metric,setMetric] = useState("ndcg5");
  const metrics = ["ndcg5","ndcg10","precision5","recall10","mrr"];
  const results = run.results[split];
  const findings = Object.values(run.fairness).flatMap(s=>Object.entries(s))
    .filter(([,s])=>Object.values(s.axes).some(a=>Object.values(a.metrics).some(m=>(m.worst??m.gap??0)>1e-10)))
    .map(([key])=>title(key));
  return <div className="space-y-5">
    <div className={panel}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div><h2 className="text-lg font-semibold">Model performance</h2>
          <p className={sub+" mt-1"}>{run.timestamp} · {date(run)} · {run.id.slice(0,10)}</p></div>
        <span className="rounded-full bg-violet-500/15 px-3 py-1 text-xs font-semibold uppercase tracking-wider text-violet-200">{run.source}</span>
      </div>
      <p className="mt-3 text-sm text-slate-300">{run.source==="synthetic" ? "Synthetic benchmark only. These metrics cannot establish real hiring performance." : "Offline evaluation on reviewed pairs. Verify approval separately."}</p>
      {(!run.current_schema || !run.tie_aware) && <p className="mt-2 text-sm text-amber-300">Legacy evaluation. Feature definitions or tie handling differ from current runs.</p>}
      <div className="my-4 flex flex-wrap items-center gap-2">
        {["test","validation"].map(s=><button key={s} type="button" aria-pressed={split===s} className={split===s?button:button+" opacity-60"} onClick={()=>setSplit(s)}>{s==="test"?"Test":"Validation"} · {run.counts[s]}</button>)}
        <span className="ml-auto">{select("Chart metric",metrics,metric,setMetric)}</span>
      </div>
      <div className="space-y-3">{Object.entries(results).map(([name,m])=>
        <div key={name} className="grid grid-cols-[7rem_1fr_3rem] items-center gap-2 text-xs sm:grid-cols-[10rem_1fr_4rem] sm:text-sm">
          <span>{title(name)}</span>
          <div className="h-2 overflow-hidden rounded-full bg-slate-800">
            <div className={"h-full rounded-full "+(run.models[name]?"bg-violet-400":"bg-cyan-400")} style={{width:((m[metric]??0)*100)+"%"}}/>
          </div>
          <span className="text-right tabular-nums">{num(m[metric])}</span>
        </div>)}</div>
      <p className={sub+" mt-3"}>Cyan · baselines &nbsp; Violet · supervised models</p>
      <div className="mt-5 overflow-x-auto">
        <table className="w-full min-w-[740px] text-right text-sm tabular-nums">
          <thead className={sub}><tr><th className="text-left">Model</th>{metrics.map(k=><th key={k}>{title(k)}</th>)}<th>ms / pair</th><th>Stable</th></tr></thead>
          <tbody>{Object.entries(results).map(([name,m])=><tr key={name} className={row}>
            <td className="py-3 text-left">{title(name)}</td>{metrics.map(k=><td key={k}>{num(m[k],4)}</td>)}
            <td>{num(m.ms_pair,2)}</td><td>{m.stable==null?"—":m.stable?"Yes":"No"}</td>
          </tr>)}</tbody>
        </table>
      </div>
    </div>
    {findings.length>0 && <p className="rounded-xl border border-amber-400/20 bg-amber-400/5 p-3 text-sm text-amber-200">Group differences observed · {[...new Set(findings)].join(", ")}</p>}
    <Fairness run={run}/>
    <section className={panel}><h2 className="mb-3 text-lg font-semibold">Model approvals</h2>
      {Object.entries(run.models).map(([key,v])=><div key={key} className={row+" flex flex-wrap items-center justify-between gap-2 py-3 text-sm"}>
        <div>{title(key)}<p className={sub+" font-mono"}>{v.version?.slice(0,16)??"No version"}</p></div>
        <span className={v.status.startsWith("Approved")?"text-emerald-300":"text-slate-300"}>{v.status}</span>
      </div>)}
      <p className={sub+" mt-3"}>Approval requires a trusted review signature and a separate offline release signature.</p>
    </section>
  </div>;
}

export default function MLMonitoring() {
  const {data,error,reload}=useMonitoring();
  const [id,setId]=useState(()=>new URLSearchParams(window.location.search).get("run")??"");
  const [source,setSource]=useState("All");
  if (!data) return <RequestState error={error} reload={reload}/>;
  const runs=data.reports.filter(r=>source==="All"||r.source===source);
  const run=runs.find(r=>r.id===id)??runs[0];
  return <div className="space-y-5">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div><h1 className="text-2xl font-bold tracking-tight">ML & fairness</h1>
        <p className="mt-1 text-sm text-slate-400">Candidate ranking · deployment and offline evaluation</p></div>
      <button className={button+" flex items-center gap-2"} onClick={reload}><RefreshCw size={15}/>Refresh</button>
    </div>
    <div className="grid gap-3 sm:grid-cols-3">
      {[[ "Serving configuration",title(data.active.model),data.active.status],
        ["Ranking runs",data.usage.runs,"Last 30 days"],["Ranking rows",data.usage.rows,"Last 30 days · includes repeat runs"]].map(([label,value,caption])=>
        <section key={label} className={panel}><p className={sub}>{label}</p><p className="my-2 text-xl font-semibold">{value}</p><p className={caption==="Verification failed"?"text-sm text-amber-300":sub}>{caption}</p></section>)}
    </div>
    <p className={sub}>Serving version · {data.active.version.slice(0,16)}{data.skipped>0 && " · "+data.skipped+" unreadable or invalid reports skipped"}{data.limited && " · Latest 50 report files only"}</p>
    <SignalPanel openRun={key=>{setSource("All");setId(key);document.getElementById("training-runs")?.scrollIntoView({behavior:"smooth"});}}/>
    <div id="training-runs" className="grid items-start gap-5 xl:grid-cols-[16rem_minmax(0,1fr)]">
      <section className={panel+" min-w-0"}>
        <h2 className="mb-3 font-semibold">Training history</h2>
        {select("Filter reports",["All","synthetic","reviewed"],source,setSource)}
        <div className="mt-3 max-h-72 space-y-2 overflow-auto xl:max-h-[620px]">
          {runs.map(r=><button key={r.id} aria-pressed={r.id===run?.id} onClick={()=>setId(r.id)}
            className={"block w-full rounded-xl border p-3 text-left text-sm "+(r.id===run?.id?"border-violet-400 bg-violet-500/15":"border-white/10 hover:bg-white/5")}>
            <span className="capitalize">{r.source}</span> · {r.counts.train} train
            <p className={sub+" my-1"}>{date(r)}</p><p className={sub}>{r.id.slice(0,8)} · {Object.keys(r.fairness).length?"Audit included":"Metrics only"}</p>
          </button>)}
        </div>
      </section>
      <div className="min-w-0">{run?<Experiment key={run.id} run={run}/>:<p className={panel}>No matching training reports available.</p>}</div>
    </div>
  </div>;
}
