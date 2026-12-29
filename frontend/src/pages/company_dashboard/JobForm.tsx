import {useState,type FormEvent} from "react";
import {DEFAULT_ZONE} from "../../lib/datetime";
import type {ApiJobInput,Job,JobDetails} from "./data";
import {JobCheck} from "./hiring/JobCheck";
import {button,field as control} from "../../components/system/styles";

const field="mt-1.5 "+control;

const types={full_time:"Full-time",part_time:"Part-time",internship:"Internship",contract:"Contract"} as const;
const modes={remote:"Remote",hybrid:"Hybrid",onsite:"On-site"} as const;
const signs={INR:"₹",USD:"$",EUR:"€",GBP:"£"} as const;
// Some browsers list India under its older name.
const zones=[...new Set([DEFAULT_ZONE,"UTC",...((Intl as unknown as {supportedValuesOf?:(k:string)=>string[]}).supportedValuesOf?.("timeZone")??[]).filter(z=>z!=="Asia/Calcutta")])];
const text=(v?:string|null)=>!v||v==="Not specified"||v==="Not Set"?"":v;
const range=(a:string,b:string)=>a&&b&&a!==b?`${a}-${b}`:a||b;

/** Create or edit a listing. Older listings open with the facts that were read from their text. */
export function JobForm({job,save,cancel}:{job?:Job;save:(input:ApiJobInput)=>Promise<void>;cancel:()=>void}) {
  const f=job?.facts,num=(v?:number|null)=>v===null||v===undefined?"":String(v);
  const [v,setV]=useState({title:job?.title??"",department:job?.department==="General"?"":job?.department??"",location:text(job?.location),skills:(job?.skills??[]).join(", "),vacancies:String(job?.vacancies??1),deadline:text(job?.deadline),zone:job?.deadlineTimezone??DEFAULT_ZONE,description:job?.description??"",
    employment:(f?.employment??"") as string,mode:(f?.mode??"") as string,low:num(f?.salary_min),high:num(f?.salary_max),currency:(f?.currency??"INR") as string,period:(f?.period??"") as string,from:num(f?.years_min),to:num(f?.years_max),grad1:num(f?.graduation_from),grad2:num(f?.graduation_to),education:f?.education??""});
  const [error,setError]=useState(""),[busy,setBusy]=useState(false);
  const set=(k:keyof typeof v)=>(e:{target:{value:string}})=>setV({...v,[k]:e.target.value});
  const submit=async(e:FormEvent)=>{
    e.preventDefault();
    const skills=v.skills.split(",").map(s=>s.trim()).filter(Boolean),n=(x:string)=>x===""?null:Number(x),over=(a:string,b:string)=>a!==""&&b!==""&&Number(a)>Number(b);
    const paid=v.low!==""||v.high!=="";
    const problem=!v.title.trim()?"Add a job title.":!skills.length?"Add at least one skill.":paid&&!v.period?"Choose whether the pay is per hour, month or year.":over(v.low,v.high)||over(v.from,v.to)||over(v.grad1,v.grad2)?"The highest value of a range is below the lowest.":"";
    if(problem) return setError(problem);
    const details:JobDetails={employment:(v.employment||null) as JobDetails["employment"],mode:(v.mode||null) as JobDetails["mode"],salary_min:n(v.low),salary_max:n(v.high),currency:paid?v.currency as JobDetails["currency"]:null,period:paid?v.period as JobDetails["period"]:null,
      years_min:n(v.from),years_max:n(v.to),graduation_from:n(v.grad1),graduation_to:n(v.grad2),education:v.education.trim()||null};
    // Other pages show these as text, so the words say the same as the fields.
    const money=(x:string)=>signs[v.currency as keyof typeof signs]+Number(x).toLocaleString("en-IN"),pay=!paid?"":Number(v.high||v.low)===0?"Unpaid":(v.low&&v.high&&v.low!==v.high?`${money(v.low)} - ${money(v.high)}`:v.low?money(v.low):`Up to ${money(v.high)}`)+` per ${v.period}`;
    // An older value that the form could not read stays as it was written.
    const keep=(now:string,old:string|undefined,readable:boolean)=>now||(readable?"":text(old));
    const years=range(v.from,v.to);
    setBusy(true);setError("");
    try {
      await save({title:v.title.trim(),department:v.department.trim(),location:v.location.trim()||(v.mode==="remote"?"Remote":""),type:v.employment?types[v.employment as keyof typeof types]:keep("",job?.type,!!f?.employment),
        experience:keep(years&&`${years} years`,job?.experience,f?.years_min!=null||f?.years_max!=null),salary:keep(pay,job?.salary,f?.salary_min!=null||f?.salary_max!=null),skills,vacancies:Number(v.vacancies)||1,description:v.description.trim(),deadline:v.deadline||null,deadline_timezone:v.deadline?v.zone:null,details});
    } catch(x) {setError(x instanceof Error?x.message:"The listing could not be saved.")} finally {setBusy(false)}
  };
  const input=(k:keyof typeof v,label:string,more:Record<string,unknown>={})=><label className="block text-sm font-medium">{label}<input className={field} name={k} value={v[k]} onChange={set(k)} {...more}/></label>;
  const pick=(k:keyof typeof v,label:string,options:Record<string,string>,none?:string)=><label className="block text-sm font-medium">{label}<select className={field} name={k} value={v[k]} onChange={set(k)}>{none&&<option value="">{none}</option>}{Object.entries(options).map(([a,b])=><option key={a} value={a}>{b}</option>)}</select></label>;
  const year={type:"number",min:1980,max:2100},count={type:"number",min:0,max:50,step:.5},amount={type:"number",min:0};
  return <form onSubmit={submit} noValidate className="space-y-4"><div className="grid gap-3 sm:grid-cols-2">{input("title","Job title",{maxLength:255})}{input("department","Department",{maxLength:255})}{pick("employment","Employment type",types,"Not stated")}{pick("mode","Work mode",modes,"Not stated")}{input("location","Location")}{input("vacancies","Vacancies",{type:"number",min:1})}</div>
    {input("skills","Required skills, separated by commas")}
    <label className="block text-sm font-medium">Description<textarea className={field} name="description" rows={6} value={v.description} onChange={set("description")} placeholder="Responsibilities, requirements and nice to have"/></label>
    <fieldset><legend className="mb-1.5 text-sm font-semibold">Pay</legend><div className="grid gap-3 sm:grid-cols-4">{input("low","From",amount)}{input("high","To",amount)}{pick("currency","Currency",signs)}{pick("period","Period",{month:"Per month",year:"Per year",hour:"Per hour"},"Choose")}</div></fieldset>
    <div className="grid gap-3 sm:grid-cols-2">{input("from","Minimum years of experience",count)}{input("to","Maximum years of experience",count)}{input("grad1","Graduation year from",year)}{input("grad2","Graduation year to",year)}{input("education","Education, for example a degree",{maxLength:200})}{input("deadline","Last day to apply",{type:"date"})}{v.deadline&&<label className="block text-sm font-medium">Timezone of the deadline<select className={field} name="zone" value={v.zone} onChange={set("zone")}>{(zones.includes(v.zone)?zones:[v.zone,...zones]).map(z=><option key={z} value={z}>{z.replace(/_/g," ")}</option>)}</select></label>}</div>
    {v.deadline&&<p className="text-sm text-soft">Applications close when this day ends in the chosen timezone.{job&&text(job.deadline)&&!job.deadlineTimezone?" No timezone was chosen for this listing before, so it has been using India time.":""}</p>}
    <p className="text-sm text-soft">Leave out what is not decided. Candidates will see it as not stated.</p>
    <JobCheck listing={()=>{const n=(x:string)=>x===""?null:Number(x),paid=v.low!==""||v.high!=="",years=range(v.from,v.to);return {title:v.title.slice(0,200),description:v.description,skills:v.skills.split(",").map(s=>s.trim()).filter(Boolean),location:v.location||null,experience:years?`${years} years`:null,type:v.employment?types[v.employment as keyof typeof types]:null,
      details:{employment:v.employment||null,mode:v.mode||null,salary_min:n(v.low),salary_max:n(v.high),currency:paid?v.currency:null,period:paid?v.period||null:null,years_min:n(v.from),years_max:n(v.to),graduation_from:n(v.grad1),graduation_to:n(v.grad2),education:v.education.trim()||null}}}}/>
    {error&&<p role="alert" className="text-sm text-bad">{error}</p>}
    <div className="flex flex-wrap gap-2"><button type="submit" disabled={busy} className={button.primary}>{busy?"Saving...":job?"Save listing":"Create Job"}</button><button type="button" onClick={cancel} className={button.secondary}>Cancel</button></div></form>;
}
