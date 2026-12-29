// RecruitO ranking monitoring
import { useState } from "react";
import { RefreshCw } from "lucide-react";
import { RequestState } from "./AdminData";
import { SignalPanel, useMonitoring, type Signals } from "./MLSignals";
import MLHistory from "./MLHistory";
import { useSearchParams } from "react-router-dom";
import { button, field, panel, heading, when } from "./adminRequests";
import { EmptyState, Notice, PageHeader, Tabs, Tag } from "../../components/system";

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
const date = (run:Run) => when(run.at);
const sub = "text-sm text-soft";
const row = "border-b border-line last:border-0";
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
    <h2 className={heading}>Fairness audit</h2>
    {!view ? <p className="mt-3 text-sm text-soft">No group audit in this report. Fairness is unassessed.</p> : <>
      <div className="my-4 flex flex-wrap gap-2">
        {select("Audit model",methods,model,setMethod)}
        {select("Scenario",scenarios,current,setScenario)}
        {select("Comparison",axes,group,setAxis)}
      </div>
      <p className="mb-4 text-sm text-ink">Top {view.k ?? "k"} review cutoff · {item.changed!=null &&
        <span>{item.changed} {current==="missing" ? "profiles without scores" : "scores changed"} of {run.counts.test} · </span>}
        {current==="missing" ? "Deliberate stress test. Follow up on missing evidence manually." :
        "Compare exposure and inclusion across groups within the same jobs."}</p>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[520px] text-right text-sm tabular-nums">
          <thead className={sub}><tr><th scope="col" className="pb-2 text-left font-medium">Measure</th><th scope="col" className="pb-2 font-medium">Gap</th><th scope="col" className="pb-2 font-medium">Worst job gap</th><th scope="col" className="pb-2 font-medium">Low / high</th><th scope="col" className="pb-2 font-medium">Jobs</th></tr></thead>
          <tbody>{Object.entries(view.metrics).map(([key,m])=>
            <tr key={key} className={row}>
              <td className="py-3 text-left">{title(key)}</td>
              {m.gap==null ? <td colSpan={3} className="text-warn">Insufficient evidence</td> :
                <><td className={m.gap>1e-10?"text-warn":""}>{num(m.gap,4)}</td>
                <td className={(m.worst??0)>1e-10?"text-warn":""}>{num(m.worst,4)}</td>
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
  return <div className="space-y-6">
    <div className={panel}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div><h2 className={heading}>Model performance</h2>
          <p className={sub+" mt-1"}>Saved {date(run)}, run {run.id.slice(0,10)}</p></div>
        <Tag tone="brand"><span className="inline-block first-letter:uppercase">{run.source} data</span></Tag>
      </div>
      <p className="mt-3 text-sm text-ink">{run.source==="synthetic" ? "Synthetic benchmark only. These metrics cannot establish real hiring performance." : "Offline evaluation on reviewed pairs. Verify approval separately."}</p>
      {(!run.current_schema || !run.tie_aware) && <p className="mt-2 text-sm text-warn">Legacy evaluation. Feature definitions or tie handling differ from current runs.</p>}
      <div className="my-4 flex flex-wrap items-center gap-2">
        {["test","validation"].map(s=><button key={s} type="button" aria-pressed={split===s} className={button+(split===s?" !border-brand !bg-brand-tint !text-brand-ink":"")} onClick={()=>setSplit(s)}>{s==="test"?"Test":"Validation"} · {run.counts[s]}</button>)}
        <span className="ml-auto">{select("Chart metric",metrics,metric,setMetric)}</span>
      </div>
      <div className="space-y-3">{Object.entries(results).map(([name,m])=>
        <div key={name} className="grid grid-cols-[7rem_1fr_3rem] items-center gap-2 text-xs sm:grid-cols-[10rem_1fr_4rem] sm:text-sm">
          <span>{title(name)}</span>
          <div className="h-2 overflow-hidden rounded-full bg-sunken">
            <div className={"h-full rounded-full "+(run.models[name]?"bg-brand":"bg-faint")} style={{width:((m[metric]??0)*100)+"%"}}/>
          </div>
          <span className="text-right tabular-nums">{num(m[metric])}</span>
        </div>)}</div>
      <p className={sub+" mt-3"}><span className="mr-4 inline-flex items-center gap-1.5"><span aria-hidden className="size-2 rounded-full bg-faint"/>Baselines</span><span className="inline-flex items-center gap-1.5"><span aria-hidden className="size-2 rounded-full bg-brand"/>Supervised models</span></p>
      <div className="mt-5 overflow-x-auto">
        <table className="w-full min-w-[740px] text-right text-sm tabular-nums">
          <thead className={sub}><tr><th scope="col" className="pb-2 text-left font-medium">Model</th>{metrics.map(k=><th key={k} scope="col" className="pb-2 font-medium">{title(k)}</th>)}<th scope="col" className="pb-2 font-medium">ms / pair</th><th scope="col" className="pb-2 font-medium">Stable</th></tr></thead>
          <tbody>{Object.entries(results).map(([name,m])=><tr key={name} className={row}>
            <td className="py-3 text-left">{title(name)}</td>{metrics.map(k=><td key={k}>{num(m[k],4)}</td>)}
            <td>{num(m.ms_pair,2)}</td><td>{m.stable==null?"—":m.stable?"Yes":"No"}</td>
          </tr>)}</tbody>
        </table>
      </div>
    </div>
    {findings.length>0 && <Notice tone="warn">Group differences observed: {[...new Set(findings)].join(", ")}</Notice>}
    <Fairness run={run}/>
    <section className={panel}><h2 className={heading + " mb-3"}>Model approvals</h2>
      {Object.entries(run.models).map(([key,v])=><div key={key} className={row+" flex flex-wrap items-center justify-between gap-2 py-3 text-sm"}>
        <div>{title(key)}<p className={sub+" font-mono"}>{v.version?.slice(0,16)??"No version"}</p></div>
        <Tag tone={v.status.startsWith("Approved")?"good":"neutral"}>{v.status}</Tag>
      </div>)}
      <p className={sub+" mt-3"}>Approval requires a trusted review signature and a separate offline release signature.</p>
    </section>
  </div>;
}

export default function MLMonitoring() {
  const {data,error,reload}=useMonitoring();
  const [params,setParams]=useSearchParams();
  const id=params.get("run")??"", view=params.get("view")??(id?"results":"alerts");
  const show=(to:string)=>setParams({view:to},{replace:true}), setId=(run:string)=>setParams({view:"results",run},{replace:true});
  const [source,setSource]=useState("All");
  if (!data) return <RequestState error={error} reload={reload}/>;
  const runs=data.reports.filter(r=>source==="All"||r.source===source);
  const run=runs.find(r=>r.id===id)??runs[0];
  return <div className="space-y-6">
    <PageHeader title="ML & fairness" text="How the candidate ranking models perform, and whether they treat groups alike.">
      <button type="button" className={button} onClick={reload}><RefreshCw size={16} aria-hidden/>Refresh</button>
    </PageHeader>
    <div className="grid gap-px overflow-hidden rounded-xl border border-line bg-line shadow-panel sm:grid-cols-3">
      {[[ "Serving configuration",title(data.active.model),data.active.status],
        ["Ranking runs",data.usage.runs.toLocaleString(),"Last 30 days"],["Ranking rows",data.usage.rows.toLocaleString(),"Last 30 days, with repeat runs"]].map(([label,value,caption])=>
        <section key={label} className="bg-surface p-4 sm:p-5"><p className={sub}>{label}</p><p className="my-2 text-xl font-semibold tracking-[-0.02em] [overflow-wrap:anywhere]">{value}</p><p className={caption==="Verification failed"?"text-sm text-warn":sub}>{caption}</p></section>)}
    </div>
    <p className={sub+" [overflow-wrap:anywhere]"}>Serving version {data.active.version.slice(0,16)}.{data.skipped>0 && ` ${data.skipped} unreadable or invalid ${data.skipped===1?"report":"reports"} skipped.`}{data.limited && " Latest 50 report files only."}</p>
    <Tabs label="Sections" items={[["alerts",`Alerts (${data.signals.alerts.length})`],["results",`Model results (${data.reports.length})`],["history","Incident history"]]} active={view} go={show}/>
    {view==="alerts" && <SignalPanel openRun={key=>{setSource("All");setId(key);}}/>}
    {view==="history" && <MLHistory/>}
    {view==="results" && <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 xl:grid-cols-[17rem_minmax(0,1fr)]">
      <section className={panel+" min-w-0"}>
        <h2 className={heading + " mb-3"}>Training history</h2>
        {select("Filter reports",["All","synthetic","reviewed"],source,setSource)}
        <div className="mt-3 max-h-72 space-y-2 overflow-auto xl:max-h-[620px]">
          {runs.map(r=><button key={r.id} type="button" aria-pressed={r.id===run?.id} onClick={()=>setId(r.id)}
            className={"rc-focus block w-full rounded-lg border p-3 text-left text-sm "+(r.id===run?.id?"border-brand bg-brand-tint":"border-line hover:bg-sunken")}>
            <span className="inline-block font-medium first-letter:uppercase">{r.source}</span>, {r.counts.train} training pairs
            <p className={sub+" my-1"}>{date(r)}</p><p className={sub}>{r.id.slice(0,8)}, {Object.keys(r.fairness).length?"audit included":"metrics only"}</p>
          </button>)}
        </div>
      </section>
      <div className="min-w-0">{run?<Experiment key={run.id} run={run}/>:<EmptyState title="No matching training reports available."/>}</div>
    </div>}
  </div>;
}
