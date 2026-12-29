import { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { Panel, Tag, TextLink, type Tone } from "./system";
import { button } from "./system/styles";
import { api } from "../lib/api";

type Evidence = {source:string; date:string; items:number; detail:string; performance:number|null;
  quality:number; weight:number; age_days:number};
type Skill = {skill:string; label?:string; claims:string[]; status:string; confidence:number|null; weighted_mean:number|null;
  deviation:number|null; conflict:boolean; history:Evidence[]; suggestion:string};
type Report = {scope:"practice"|"company"; skills:Skill[]; version:string; as_of:string};

const tones: Record<string,Tone> = {"Verified":"good","Partially Verified":"info","Unverified":"warn"};
const order = ["Verified","Partially Verified","Unverified"];
const nameOf = (s:Skill) => <span className={s.label&&s.label!==s.skill?undefined:"capitalize"}>{s.label??s.skill}</span>;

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
  // A skill without a single scored result has nothing of its own to say yet, so those share one group.
  const bare=(s:Skill)=>!s.history.length&&s.confidence===null&&!s.conflict;
  const skills=[...(report?.skills??[])].sort((a,b)=>(order.indexOf(a.status)+4)%4-(order.indexOf(b.status)+4)%4);
  const scored=skills.filter(s=>!bare(s)), waiting=skills.filter(bare);
  return <Panel aria-labelledby="skill-verification" className="min-w-0">
    <header className="flex flex-wrap items-center justify-between gap-3 px-5 pt-4">
      <h2 id="skill-verification" className="text-[15px] font-semibold tracking-normal">Skill verification</h2>
      <button type="button" className={button.secondary} onClick={()=>setVersion(v=>v+1)}><RefreshCw size={14} aria-hidden/>Refresh evidence</button>
    </header>
    <div className="space-y-3 px-5 pb-5 pt-2 text-sm">
    <p className="max-w-[80ch] text-soft">{application
      ? "Job-relevant claims and your company’s submitted assessments only. Tests may relate to other roles at your company. Private practice is excluded."
      : "What your practice shows for each skill. Only you see this. Recruiters see a separate report based on their company’s assessments."}
      {" "}It describes assessed performance and does not certify professional competence.</p>
    {!application&&<p><TextLink to="/dashboard/projects?view=skills">See practical evidence from your projects</TextLink></p>}
    {result?.key!==key ? <p role="status">Loading evidence…</p>
      : !report ? <p role="alert">Evidence unavailable. Check access or refresh.</p>
      : <>
        <details>
          <summary className="rc-focus w-fit cursor-pointer rounded font-medium text-brand-ink">How confidence is calculated</summary>
          <div className="mt-2 max-w-[80ch] space-y-2 text-soft">
            <p>Resume, profile and project claims add no points. Only the newest result for a repeated task counts. Each attempt contributes once per skill and evidence type.</p>
            <p>Coding quality is 1 for independent or company work, 0.45 with hints, 0.35 if assistance is unknown and 0 after viewing a solution. Quiz quality reaches 0.8 at three answers. Interviews carry 0.5, or 0.2 for heuristic practice feedback. Weight halves every year.</p>
            <p>Confidence is the weighted mean minus half the weighted mean absolute deviation, scaled by total weight up to 1.6. Conflicting results below 50% and at least 75% within 180 days cap confidence at 59.</p>
            <p>Verified requires 75 confidence and two results of at least 75% with quality at least 0.75 within a year, including one within 180 days. Otherwise, 40 confidence and a mean of 60% support partial verification. Weak results are unverified. Sparse evidence can remain inconclusive.</p>
            <p>{report.version} · {report.as_of} UTC</p>
          </div>
        </details>
        {!report.skills.length && <p className="text-sm">{application ? "No recognized claims match these job requirements." : "Add technical skills to your profile or upload a resume to begin."}</p>}
      </>}
    </div>
    {scored.length>0 && <ul className="divide-y divide-line border-t border-line">{scored.map(s=><li key={s.skill} className="space-y-1.5 px-5 py-4 text-sm">
      <div className="flex flex-wrap items-center gap-2"><h3 className="text-[15px] font-medium tracking-normal">{nameOf(s)}</h3><Tag tone={tones[s.status]}>{s.status}</Tag>
        <span className="tabular-nums sm:ml-auto">{s.confidence===null?"No score":"Confidence "+s.confidence+"/100"}</span></div>
      <p className="text-soft">{s.claims.length?"Listed in "+s.claims.join(", "):"Not listed by the candidate"}</p>
      {s.conflict&&<p className="font-medium">Conflicting recent results</p>}
      {!application&&<p>{s.suggestion}</p>}
      {s.history.length>0&&<details>
        <summary className="rc-focus w-fit cursor-pointer rounded font-medium text-brand-ink">Evidence history ({s.history.length})</summary>
        {s.weighted_mean!==null&&<p className="my-2">Weighted mean {s.weighted_mean}% · Deviation {s.deviation} points</p>}
        {s.history.map((e,i)=><div key={i} className="mt-2 border-t border-line pt-2">
          <div className="flex flex-wrap justify-between gap-2"><strong className="font-medium">{e.source}</strong><span>{e.date} · {e.items} item(s)</span></div>
          <p className="break-words text-soft">{e.detail}{e.weight>0 && <> · {e.performance}% · Quality {e.quality} · Weight {e.weight}</>}</p>
        </div>)}
      </details>}
    </li>)}</ul>}
    {waiting.length>0 && <div className="space-y-3 border-t border-line px-5 py-4 text-sm">
      <div className="flex flex-wrap items-center gap-2"><Tag>{waiting[0].status}</Tag><span className="text-soft">{waiting.length} skill{waiting.length===1?"":"s"} without a scored result</span></div>
      <ul className="grid gap-x-8 sm:grid-cols-2">{waiting.map(s=><li key={s.skill} className="flex flex-wrap justify-between gap-x-4 border-b border-line py-2"><span className="font-medium">{nameOf(s)}</span><span className="text-soft">{s.claims.join(", ")}</span></li>)}</ul>
      {!application&&<p>To get a result, complete a scored coding exercise or a technical quiz on the skill. <TextLink to="/dashboard/mock-practice">Open Mock Practice</TextLink></p>}
    </div>}
  </Panel>;
}
