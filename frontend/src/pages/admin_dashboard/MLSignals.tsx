// RecruitO ranking — one shared poll for the entire authenticated admin layout.
import { createContext, useContext, type ReactNode } from "react";
import MLHistory from "./MLHistory";
import { Link } from "react-router-dom";
import { Activity } from "lucide-react";
import { panel, useAdmin } from "./adminRequests";
import type { Dashboard } from "./MLMonitoring";

type Alert = {
  type:"performance"|"drift"|"deployment"|"fairness"|"invariance";
  source:string; model:string; metric:string; previous?:number; value:number; limit:number;
  axis?:string; scenario?:string; measure?:string; report?:string; baseline?:string;
};
export type Signals = {
  policy:{interval_seconds:number;window_days:number;ks_floor:number;performance_drop:number;fairness_gap:number;fairness_ratio:number};
  checked:string; comparisons:number; audits:number; available:boolean; alerts:Alert[];
  drift:{eligible:number; insufficient:number; shifted:number; minimum:number; peak:number|null};
};
type State = ReturnType<typeof useAdmin<Dashboard>>;
const Context = createContext<State | null>(null);

export function MonitoringProvider({children}:{children:ReactNode}) {
  const state=useAdmin<Dashboard>("ml-monitoring",60000);
  return <Context.Provider value={state}>{children}</Context.Provider>;
}

export function useMonitoring() {
  const value=useContext(Context);
  if (!value) throw new Error("Missing admin monitoring provider");
  return value;
}

export function MonitoringBadge() {
  const {data,error}=useMonitoring();
  const count=data?.signals.alerts.length;
  const text=error?"ML offline":count==null?"ML …":"ML alerts · "+count;
  return <Link to="/admin/ml-monitoring" aria-live="polite"
    className={"flex shrink-0 items-center gap-1 whitespace-nowrap rounded-xl px-2 py-1.5 text-xs "+(count||error?"bg-amber-400/10 text-amber-200":"bg-white/5 text-slate-300")}>
    <Activity size={14}/>{text}
  </Link>;
}

const names:Record<string,string> = {
  ndcg5:"NDCG@5",ndcg10:"NDCG@10",precision5:"Precision@5",recall10:"Recall@10",mrr:"MRR",
  top_k:"Top-k inclusion",coverage:"Coverage",tpr:"True positive rate",fpr:"False positive rate",exposure:"Exposure",
  logistic:"Logistic regression",lightgbm:"LightGBM",lambdamart:"LambdaMART",
  drift:"Score drift",performance:"Performance drop",deployment:"Approval check",fairness:"Group disparity",
  invariance:"Matched profile changes",
};
const label=(s:string)=>names[s]??s;
const fmt=(n:number)=>n.toFixed(3);
function detail(a:Alert) {
  switch(a.type){
    case "deployment":return "Model verification failed. ATS is serving. Check the release signatures.";
    case "drift":return `Largest flagged KS distance ${fmt(a.value)} ≥ ${fmt(a.limit)}. Check changes in applicant mix and parsing.`;
    case "performance":return `${label(a.metric)} fell from ${fmt(a.previous!)} to ${fmt(a.value)} against run ${a.baseline?.slice(0,8)}. Compare the held-out results.`;
    case "invariance":return `${a.value} scores changed in the ${a.scenario} scenario. Review the evidence filters.`;
    case "fairness":return `${label(a.metric)} ${a.measure} ${fmt(a.value)} ${a.measure==="gap"?"≥":"<"} ${a.limit} · ${a.scenario} / ${a.axis}. Inspect group support and job-level gaps.`;
  }
}

export function SignalPanel({openRun}:{openRun?:(id:string)=>void}) {
  const {data,error}=useMonitoring();
  if (!data) return <p role="status">{error?"ML alerts unavailable. Retrying automatically.":"Checking ML alerts…"}</p>;
  const {checked,comparisons,available,alerts,drift,policy}=data.signals;
  return <><section className={panel+" space-y-3 text-sm"}>
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h2 className="text-lg font-semibold">Drift & alerts</h2>
      <span className="text-xs text-slate-400">Checked {new Date(checked).toLocaleTimeString()} · dashboard refresh 60 s</span>
    </div>
    <div className="grid gap-2 sm:grid-cols-3">
      {[
        ["Live score drift",drift.eligible?`${drift.shifted} of ${drift.eligible} jobs flagged · peak KS ${fmt(drift.peak!)}`:"Insufficient ranking history"],
        ["Test performance",comparisons?comparisons+" matched comparisons":"No comparable test runs"],
        ["Fairness",available?"Group metrics available":"Insufficient audit evidence"],
      ].map(([key,value])=><div key={key} className="rounded-xl bg-slate-950/60 p-3">
        <p className="text-xs text-slate-400">{key}</p><p className="mt-1">{value}</p>
      </div>)}
    </div>
    <div role="status" className="text-sm">{alerts.length?alerts.length+" active alerts":"No active alerts from available checks"}</div>
    <div className="max-h-72 space-y-2 overflow-y-auto">
      {alerts.map((a,i)=><article key={i} className="rounded-xl border border-amber-400/20 bg-amber-400/5 p-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <strong className="text-amber-200">{label(a.type)} · {label(a.model)} · {a.source}</strong>
          {a.report && (openRun?<button className="text-violet-200 underline" onClick={()=>openRun(a.report!)}>Inspect {a.report.slice(0,8)}</button>:
            <Link className="text-violet-200 underline" to={"/admin/ml-monitoring?run="+a.report}>Inspect run</Link>)}
        </div>
        <p className="mt-1 text-slate-300">{detail(a)}</p>
      </article>)}
    </div>
    <div className="flex flex-wrap justify-between gap-2 text-xs">
      <span>Background scan interval · {policy.interval_seconds} s</span>
      <Link className="text-violet-200 underline" to="/admin/settings#ml-settings">Configure ML alerts</Link>
    </div>
    <details className="text-xs leading-5 text-slate-400">
      <summary className="cursor-pointer text-slate-300">How checks work</summary>
      Two adjacent {policy.window_days}-day windows · same serving version and job · at least {drift.minimum} distinct applications per window.
      {" "}{drift.insufficient} jobs lacked volume. KS measures score distribution changes, not accuracy.
      {" "}Minimum KS distance {policy.ks_floor}. Offline alerts use a {policy.performance_drop} quality drop, a {policy.fairness_gap} group gap or a ratio below {policy.fairness_ratio}. 
      Synthetic results are separate from live evidence. Deliberate missing-data stress tests are excluded.
      Checks flag conditions for review and never change a model or hiring decision.
    </details>
  </section><MLHistory/></>;
}
