import { useState } from "react";
import CompanyLayout from "./CompanyLayout";
import TwoFactor from "../../components/TwoFactor";
import { usePreferences, type CompanyPreferences } from "../../lib/usePreferences";
import { Notice, PageHeader, Panel, Placeholder, Tabs } from "../../components/system";
import { button, field, label as name } from "../../components/system/styles";

const tabs=["Interview","AI","Workflow","Notifications","Security"];
const help="text-sm text-soft";

export default function Settings() {
  const [tab,setTab]=useState(tabs[0]);
  const {data,busy,error,notice,update,reload,save}=usePreferences<CompanyPreferences>();
  const header=<PageHeader title="Settings" text="Defaults for interviews, scoring, stages and alerts."/>;
  if (!data) return <CompanyLayout><div className="mx-auto max-w-7xl"><div className="max-w-5xl space-y-6">{header}{error?<Notice tone="bad">{error} <button type="button" className="rc-focus rounded font-medium underline underline-offset-4" onClick={reload}>Retry</button></Notice>:<div role="status"><span className="sr-only">Loading settings...</span><Placeholder className="h-64"/></div>}</div></div></CompanyLayout>;
  const p=data.preferences;
  function toggle(key:"auto_terminate"|"email_new_applicants"|"email_flagged",label:string) {
    return <label className="flex cursor-pointer items-center justify-between gap-4 border-t border-line pt-4 text-sm font-medium first:border-0 first:pt-0">{label}
      <input role="switch" type="checkbox" className="size-5 shrink-0 accent-brand" checked={p[key]} onChange={e=>update({[key]:e.target.checked})}/></label>;
  }
  function number(key:"duration"|"max_warnings"|"min_score",label:string,min:number,max:number) {
    return <label className="block"><span className={name}>{label}</span>
      <input type="number" className={field+" max-w-40"} min={min} max={max} required value={Number.isNaN(p[key])?"":p[key]}
        onChange={e=>update({[key]:e.target.valueAsNumber})}/></label>;
  }
  const invalid = p.stages.some(x=>!x.trim()) || new Set(p.stages.map(s=>s.trim().toLowerCase())).size!==p.stages.length;
  const validRange = (value:number, min:number, max:number) =>
    Number.isInteger(value) && value>=min && value<=max;
  const limitsValid = validRange(p.max_warnings,1,20) && validRange(p.duration,5,480)
    && validRange(p.min_score,0,10);
  return <CompanyLayout><div className="mx-auto max-w-7xl"><div className="max-w-5xl space-y-6">
    {header}
    <Tabs label="Settings" items={tabs.map(t=>[t,t] as const)} active={tab} go={setTab}/>
    <div hidden={tab!=="Security"}><TwoFactor enabled={data.two_factor} remaining={data.recovery_remaining}/></div>
    {tab!=="Security" && <Panel><form className="space-y-5 p-5" onSubmit={e=>{e.preventDefault();void save();}}>
      <fieldset disabled={busy} className="space-y-5 min-w-0">
        {tab==="Interview" && <>
          <p className={help}>New hiring interviews keep the settings in effect when scheduled.</p>
          {number("duration","Default interview duration in minutes",5,480)}
          {number("max_warnings","Maximum interviewer-issued warnings",1,20)}
          {toggle("auto_terminate","Cancel the scheduled interview at the warning limit")}
        </>}
        {tab==="AI" && <>
          <p className={help}>Set the scoring rubric for new hiring interviews. Candidate practice scores remain private.</p>
          {number("min_score","Minimum passing score out of 10",0,10)}
          <label className="block"><span className={name}>Evaluation mode</span>
            <select className={field+" max-w-sm"} value={p.mode} onChange={e=>update({mode:e.target.value})}>
              {["Balanced","Technical Focused","Communication Focused"].map(x=><option key={x}>{x}</option>)}
            </select>
          </label>
          <p className={help}>Balanced weights both ratings equally. Focused modes give the selected rating 70% of the score.</p>
        </>}
        {tab==="Workflow" && <>
          <p className={help}>Set internal stages for applicant details. Existing stage assignments keep their names until reassigned.</p>
          {p.stages.map((value,i)=><div className="flex gap-2" key={i}>
            <input required maxLength={60} aria-label={"Stage "+(i+1)} value={value} className={field}
              onChange={e=>update({stages:p.stages.map((s,j)=>i===j?e.target.value:s)})}/>
            <button type="button" className={button.secondary} aria-label={"Remove stage "+(i+1)} disabled={p.stages.length===1} onClick={()=>update({stages:p.stages.filter((_,j)=>i!==j)})}>Remove</button>
          </div>)}
          <button type="button" className={button.secondary} disabled={p.stages.length>=20} onClick={()=>update({stages:[...p.stages,""]})}>Add stage</button>
        </>}
        {tab==="Notifications" && <>
          {toggle("email_new_applicants","Email alerts for new applicants")}
          {toggle("email_flagged","Email alerts when an interview reaches the warning limit")}
        </>}
      </fieldset>
      {invalid && <p role="alert" className="text-sm text-bad">Each workflow stage must have a unique name.</p>}
      {!limitsValid && <p role="alert" className="text-sm text-bad">Check your whole-number limits. Duration must be 5 to 480 minutes, warnings 1 to 20, and score 0 to 10.</p>}
      <button className={button.primary} disabled={busy||invalid||!limitsValid}>{busy?"Saving...":"Save preferences"}</button>
      {notice && <Notice tone="good">{notice}</Notice>}
      {error && <Notice tone="bad">{error}</Notice>}
    </form></Panel>}
  </div></div></CompanyLayout>;
}
