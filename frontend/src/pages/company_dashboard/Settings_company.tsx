import { useState } from "react";
import CompanyLayout from "./CompanyLayout";
import TwoFactor from "../../components/TwoFactor";
import { usePreferences, type CompanyPreferences } from "../../lib/usePreferences";

const tabs=["Interview","AI","Workflow","Notifications","Security"];
const field="w-full bg-transparent border border-slate-400/50 rounded-xl p-3 mt-2";
const action="px-4 py-2 bg-indigo-600 text-white rounded-xl disabled:opacity-50";

export default function Settings() {
  const [tab,setTab]=useState(tabs[0]);
  const {data,busy,error,notice,update,reload,save}=usePreferences<CompanyPreferences>();
  if (!data) return <CompanyLayout>{error?<button onClick={reload}>{error} Retry</button>:<p>Loading settings...</p>}</CompanyLayout>;
  const p=data.preferences;
  function toggle(key:"auto_terminate"|"email_new_applicants"|"email_flagged",label:string) {
    return <label className="flex justify-between gap-4 items-center">{label}
      <input role="switch" type="checkbox" className="w-5 h-5 accent-indigo-500" checked={p[key]} onChange={e=>update({[key]:e.target.checked})}/></label>;
  }
  function number(key:"duration"|"max_warnings"|"min_score",label:string,min:number,max:number) {
    return <label className="block">{label}
      <input type="number" className={field} min={min} max={max} required value={Number.isNaN(p[key])?"":p[key]}
        onChange={e=>update({[key]:e.target.valueAsNumber})}/></label>;
  }
  const invalid = p.stages.some(x=>!x.trim()) || new Set(p.stages.map(s=>s.trim().toLowerCase())).size!==p.stages.length;
  const validRange = (value:number, min:number, max:number) =>
    Number.isInteger(value) && value>=min && value<=max;
  const limitsValid = validRange(p.max_warnings,1,20) && validRange(p.duration,5,480)
    && validRange(p.min_score,0,10);
  return <CompanyLayout><div className="max-w-4xl space-y-5 text-gray-900 dark:text-white">
    <h1 className="text-2xl font-bold">Settings</h1>
    <div className="flex flex-wrap gap-2">
      {tabs.map(t=><button key={t} aria-pressed={t===tab} onClick={()=>setTab(t)}
        className={t===tab?action:"px-3 py-2 rounded-xl border border-slate-400/30"}>{t}</button>)}
    </div>
    <div hidden={tab!=="Security"}><TwoFactor enabled={data.two_factor} remaining={data.recovery_remaining}/></div>
    {tab!=="Security" && <form className="p-5 rounded-2xl border border-slate-400/30 space-y-5" onSubmit={e=>{e.preventDefault();void save();}}>
      <fieldset disabled={busy} className="space-y-5 min-w-0">
        {tab==="Interview" && <>
          <p>New hiring interviews keep the settings in effect when scheduled.</p>
          {number("duration","Default interview duration in minutes",5,480)}
          {number("max_warnings","Maximum interviewer-issued warnings",1,20)}
          {toggle("auto_terminate","Cancel the scheduled interview at the warning limit")}
        </>}
        {tab==="AI" && <>
          <p>Set the scoring rubric for new hiring interviews. Candidate practice scores remain private.</p>
          {number("min_score","Minimum passing score out of 10",0,10)}
          <label className="block">Evaluation mode
            <select className={field+" dark:bg-slate-900"} value={p.mode} onChange={e=>update({mode:e.target.value})}>
              {["Balanced","Technical Focused","Communication Focused"].map(x=><option key={x}>{x}</option>)}
            </select>
          </label>
          <p className="text-sm">Balanced weights both ratings equally. Focused modes give the selected rating 70% of the score.</p>
        </>}
        {tab==="Workflow" && <>
          <p>Set internal stages for applicant details. Existing stage assignments keep their names until reassigned.</p>
          {p.stages.map((value,i)=><div className="flex gap-2" key={i}>
            <input required maxLength={60} aria-label={"Stage "+(i+1)} value={value} className={field}
              onChange={e=>update({stages:p.stages.map((s,j)=>i===j?e.target.value:s)})}/>
            <button type="button" disabled={p.stages.length===1} onClick={()=>update({stages:p.stages.filter((_,j)=>i!==j)})}>Remove</button>
          </div>)}
          <button type="button" className={action} disabled={p.stages.length>=20} onClick={()=>update({stages:[...p.stages,""]})}>Add stage</button>
        </>}
        {tab==="Notifications" && <>
          {toggle("email_new_applicants","Email alerts for new applicants")}
          {toggle("email_flagged","Email alerts when an interview reaches the warning limit")}
        </>}
      </fieldset>
      {invalid && <p role="alert">Each workflow stage must have a unique name.</p>}
      {!limitsValid && <p role="alert">Check your whole-number limits. Duration must be 5 to 480 minutes, warnings 1 to 20, and score 0 to 10.</p>}
      <button className={action} disabled={busy||invalid||!limitsValid}>{busy?"Saving...":"Save preferences"}</button>
      {notice && <p role="status">{notice}</p>}
      {error && <p role="alert" className="text-rose-500">{error}</p>}
    </form>}
  </div></CompanyLayout>;
}
