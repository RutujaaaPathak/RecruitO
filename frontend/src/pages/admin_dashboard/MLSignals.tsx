// RecruitO ranking — one shared poll for the entire authenticated admin layout.
import { createContext, useContext, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Activity } from "lucide-react";
import { panel, useAdmin, when } from "./adminRequests";
import { Facts, Notice, Placeholder, Tag, TextLink } from "../../components/system";
import { button as buttons } from "../../components/system/styles";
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
  return <Link to="/admin/ml-monitoring" aria-live="polite" aria-label={text} title={text}
    className={"rc-focus mr-1 flex h-7 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md px-2 text-xs font-medium "+(count||error?"bg-warn-tint text-warn":"bg-sunken text-soft")}>
    <Activity size={14} aria-hidden/><span className="hidden sm:inline">{text}</span><span className="sm:hidden">{error?"!":count??"…"}</span>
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
  const [all,setAll]=useState(false);
  if (!data) return error ? <Notice tone="warn">Ranking alerts are unavailable. RecruitO tries again by itself.</Notice> : <div role="status"><span className="sr-only">Checking ranking alerts...</span><Placeholder className="h-64"/></div>;
  const {checked,comparisons,available,alerts,drift,policy}=data.signals;
  const link="rc-focus shrink-0 rounded font-medium text-brand-ink underline-offset-4 hover:underline";
  return <section aria-labelledby="signals" className={panel+" space-y-5 text-sm"}>
    <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-2">
      <div><h2 id="signals" className="text-[15px] font-semibold tracking-normal">Drift & alerts</h2>
        <p role="status" className="mt-1 text-soft">{alerts.length?`${alerts.length} active ${alerts.length===1?"alert":"alerts"}`:"No active alerts from available checks"}, checked {when(checked)}</p></div>
      <TextLink to="/admin/settings?view=ranking">Configure ML alerts</TextLink>
    </div>
    <Facts items={[
      ["Live score drift",drift.eligible?`${drift.shifted} of ${drift.eligible} jobs flagged, peak KS ${fmt(drift.peak!)}`:"Insufficient ranking history"],
      ["Test performance",comparisons?comparisons+" matched comparisons":"No comparable test runs"],
      ["Fairness",available?"Group metrics available":"Insufficient audit evidence"],
    ]}/>
    {alerts.length>0 && <ul className="divide-y divide-line border-y border-line">{alerts.slice(0,all?undefined:5).map((a,i)=><li key={i} className="flex flex-wrap items-start justify-between gap-x-6 gap-y-1 py-3.5">
      <div className="min-w-0 max-w-[85ch]"><p className="flex flex-wrap items-center gap-2"><Tag tone="warn">{label(a.type)}</Tag><b className="font-medium">{label(a.model)}</b><span className="text-faint">{a.source==="synthetic"?"Synthetic data":a.source==="live"?"Live data":a.source}</span></p>
        <p className="mt-1.5 text-soft">{detail(a)}</p></div>
      {a.report && (openRun?<button type="button" className={link} onClick={()=>openRun(a.report!)}>Inspect {a.report.slice(0,8)}</button>:<Link className={link} to={"/admin/ml-monitoring?run="+a.report}>Inspect run</Link>)}
    </li>)}</ul>}
    {!all && alerts.length>5 && <button type="button" className={buttons.text} onClick={()=>setAll(true)}>Show all {alerts.length} alerts</button>}
    <details className="leading-6 text-soft">
      <summary className="rc-focus w-fit cursor-pointer rounded font-medium text-brand-ink">How checks work</summary>
      <p className="mt-2 max-w-[80ch]">The live check compares two neighboring {policy.window_days}-day windows for the same model version and job, with at least {drift.minimum} different applicants in each. {drift.insufficient} jobs had too few. KS shows how far the scores moved, not how accurate they are, and counts from {policy.ks_floor}.</p>
      <p className="mt-2 max-w-[80ch]">Test alerts start at a {policy.performance_drop} drop in quality, a {policy.fairness_gap} gap between groups or a ratio below {policy.fairness_ratio}. Synthetic results are kept apart from live ones, and deliberate missing-data tests are left out. The background scan runs every {policy.interval_seconds} seconds.</p>
      <p className="mt-2 max-w-[80ch]">Checks flag conditions for review and never change a model or hiring decision.</p>
    </details>
  </section>;
}
