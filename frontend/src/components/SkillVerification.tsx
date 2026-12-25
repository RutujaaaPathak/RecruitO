import { useEffect, useState } from "react";
import { ShieldCheck, RefreshCw } from "lucide-react";
import { api } from "../lib/api";

type Evidence = {source:string; date:string; items:number; detail:string; performance:number|null;
  quality:number; weight:number; age_days:number};
type Skill = {skill:string; claims:string[]; status:string; confidence:number|null; weighted_mean:number|null;
  deviation:number|null; conflict:boolean; history:Evidence[]; suggestion:string};
type Report = {scope:"practice"|"company"; skills:Skill[]; version:string; as_of:string};

const colors: Record<string,string> = {
  "Verified":"bg-emerald-500/15 text-emerald-700 dark:text-emerald-300",
  "Partially Verified":"bg-blue-500/15 text-blue-700 dark:text-blue-300",
  "Unverified":"bg-amber-500/15 text-amber-700 dark:text-amber-300",
};

export default function SkillVerification({application}:{application?:{id:number;job_id:number}}) {
  const path = application ? `/jobs/${application.job_id}/applications/${application.id}/skill-verification`
    : "/profile/skill-verification";
  const [version,setVersion]=useState(0);
  const [result,setResult]=useState<{key:string;report?:Report}>();
  const key=path+"#"+version;
  useEffect(()=>{
    let current=true;
    api.get<Report>(path).then(report=>{if(current)setResult({key,report});})
      .catch(()=>{if(current)setResult({key});});
    return ()=>{current=false;};
  },[path,key]);
  const report=result?.key===key ? result.report : undefined;
  return <section className="min-w-0 rounded-2xl border border-slate-400/25 p-4 sm:p-6">
    <header className="flex flex-wrap items-center justify-between gap-3">
      <h2 className="flex items-center gap-2 text-xl font-semibold"><ShieldCheck size={21}/>Skill verification</h2>
      <button type="button" onClick={()=>setVersion(v=>v+1)} className="flex items-center gap-2 rounded-lg border border-slate-400/30 px-3 py-2 text-sm">
        <RefreshCw size={14}/>Refresh evidence</button>
    </header>
    <p className="mt-2 text-sm opacity-80">{application
      ? "Job-relevant claims and your company’s submitted assessments only. Tests may relate to other roles at your company. Private practice is excluded."
      : "Your private practice report. Recruiters see a separate report based on their company’s assessments."}
      {" "}Verification describes assessed performance. It does not certify professional competence.</p>
    {result?.key!==key ? <p role="status" className="mt-4">Loading evidence…</p>
      : !report ? <p role="alert" className="mt-4">Evidence unavailable. Check access or refresh.</p>
      : <>
        <details className="my-4 text-sm">
          <summary className="cursor-pointer font-medium">How confidence is calculated</summary>
          <div className="mt-2 space-y-2 opacity-80">
            <p>Resume, profile and project claims add no points. Only the newest result for a repeated task counts. Each attempt contributes once per skill and evidence type.</p>
            <p>Coding quality is 1 for independent or company work, 0.45 with hints, 0.35 if assistance is unknown and 0 after viewing a solution. Quiz quality reaches 0.8 at three answers. Interviews carry 0.5, or 0.2 for heuristic practice feedback. Weight halves every year.</p>
            <p>Confidence is the weighted mean minus half the weighted mean absolute deviation, scaled by total weight up to 1.6. Conflicting results below 50% and at least 75% within 180 days cap confidence at 59.</p>
            <p>Verified requires 75 confidence and two results of at least 75% with quality at least 0.75 within a year, including one within 180 days. Otherwise, 40 confidence and a mean of 60% support partial verification. Weak results are unverified. Sparse evidence can remain inconclusive.</p>
            <p>{report.version} · {report.as_of} UTC</p>
          </div>
        </details>
        {!report.skills.length && <p className="text-sm">{application ? "No recognized claims match these job requirements." : "Add technical skills to your profile or upload a resume to begin."}</p>}
        <div className="grid min-w-0 gap-3">
          {report.skills.map(s=><article key={s.skill} className="min-w-0 rounded-xl border border-slate-400/25 p-4">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="font-semibold capitalize">{s.skill}</h3>
              <span className={"rounded-full px-2.5 py-1 text-xs font-semibold "+(colors[s.status]||"bg-slate-400/20")}>{s.status}</span>
              <span className="text-sm sm:ml-auto">{s.confidence===null?"No score":"Confidence "+s.confidence+"/100"}</span>
            </div>
            <p className="mt-1 text-xs opacity-75">{s.claims.join(" · ")}</p>
            {s.conflict&&<p className="mt-2 text-sm font-semibold">Conflicting recent results</p>}
            {!application&&<p className="mt-2 text-sm">{s.suggestion}</p>}
            {s.history.length>0&&<details className="mt-3 text-sm">
              <summary className="cursor-pointer font-medium">Evidence history ({s.history.length})</summary>
              {s.weighted_mean!==null&&<p className="my-2">Weighted mean {s.weighted_mean}% · Deviation {s.deviation} points</p>}
              {s.history.map((e,i)=><div key={i} className="mt-2 border-t border-slate-400/20 pt-2">
                <div className="flex flex-wrap justify-between gap-2"><strong>{e.source}</strong><span>{e.date} · {e.items} item(s)</span></div>
                <p className="break-words opacity-80">{e.detail}{e.weight>0 && <> · {e.performance}% · Quality {e.quality} · Weight {e.weight}</>}</p>
              </div>)}
            </details>}
          </article>)}
        </div>
      </>}
  </section>;
}
