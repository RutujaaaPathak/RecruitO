import {useState} from "react";
import {useNavigate} from "react-router-dom";
import {assessmentFormToPayload,createAssessment,emptyAssessmentForm,SECTION_TYPES,SECTION_TYPE_LABELS,validateAssessmentForm,type AssessmentSectionType} from "../../lib/assessments";
import AssessmentFormFields from "./AssessmentFormFields";
import {button,field,label,panel} from "../../components/system/styles";

export default function TestBuilder(){
 const navigate=useNavigate();
 const [form,setForm]=useState({...emptyAssessmentForm(),duration:"30"});
 const [kind,setKind]=useState<AssessmentSectionType>("aptitude");
 const [error,setError]=useState("");
 const [busy,setBusy]=useState(false);
 const spoken=kind==="hr"||kind==="technical_interview";
 return <form className={panel+" space-y-4 p-5"} onSubmit={async e=>{
   e.preventDefault();
   const data=new FormData(e.currentTarget);
   const invalid=validateAssessmentForm(form);
   if(invalid||!form.duration)return setError(invalid||"Set a duration in minutes.");
   setBusy(true);
   setError("");
   try{
     const test=await createAssessment({...assessmentFormToPayload(form),initial_section:kind,
       requirement:String(data.get("focus")).trim(),target_percent:Number(data.get("target")),interview_count:Number(data.get("count")||5)});
     navigate("/company/assessments/"+test.id);
   }catch(err){
     setError(err instanceof Error?err.message:"Could not create test.");
     setBusy(false);
   }
 }}>
 <h2 className="text-[15px] font-semibold tracking-[-0.01em]">Configure assessment</h2>
 <div className="grid sm:grid-cols-2 gap-4">
 <label><span className={label}>Assessment type</span><select className={field} value={kind} onChange={e=>setKind(e.target.value as AssessmentSectionType)}>
 {SECTION_TYPES.map(t=><option key={t} value={t}>{t==="hr"?"HR Interview":t==="coding"?"Coding / DSA":SECTION_TYPE_LABELS[t]}</option>)}</select></label>
 <label><span className={label}>Job requirement or topic</span><input name="focus" className={field} required pattern=".*[^ ].*" maxLength={120}/></label>
 <label><span className={label}>Section target (%)</span><input name="target" className={field} type="number" required min={1} max={100} defaultValue={70}/></label>
 {spoken&&<label><span className={label}>Spoken questions</span><input name="count" className={field} type="number" required min={1} max={7} defaultValue={5}/></label>}
 </div>
 <AssessmentFormFields form={form} onChange={setForm} draftOnly/>
 <p className="text-sm text-soft">{spoken?"Review generated questions before publishing. If questions cannot be generated, standard ones are used.":kind==="coding"?"After saving, expand the coding section and choose Generate with AI to create problems and tests.":"Expand the section to add questions after saving."} Use Edit to publish, then assign candidates.</p>
 {error&&<p role="alert" className="text-sm text-bad">{error}</p>}
 <button disabled={busy} className={button.primary}>{busy?"Preparing draft...":"Save draft"}</button>
 </form>
}
