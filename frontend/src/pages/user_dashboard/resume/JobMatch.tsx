import {useState} from "react";
import {Button} from "@/components/ui/button";
import {api} from "../../../lib/api";
import {ActionState,Consent,LoadState,Pick,Report,VersionPick,field,get,inset,muted,panel,plural,primary,quiet,root,useAction,useLoad,type Learning,type Match,type Target,type Version} from "./shared";

export type Job={id:number;title:string;company_name:string|null;status:string};
type Result=Match&{version:{id:number;name:string;revision:number};target:Target;notice:string;learning:Learning;elsewhere:{requirement:string;skill:string;state:string;reason:string}[]};
type Row={id:number;name:string;default:boolean;ats:number|null;semantic:number|null;mandatory:number;evidenced:number;preferred:number;preferred_evidenced:number;shown:string[];missing:string[]};

/** Choose a RecruitO job, an earlier one, or paste a description. */
export function TargetPick({job,ready,button,busy}:{job?:number;ready:(t:Target)=>Promise<void>;button:string;busy:boolean}) {
  const jobs=useLoad(()=>api.get<Job[]>("/jobs"),"jobs"),old=useLoad(()=>get<Target[]>("/targets"),"targets");
  const [choice,setChoice]=useState(job?`job:${job}`:"");
  const [text,setText]=useState({title:"",company:"",description:""});
  const [ai,setAi]=useState(false);
  const action=useAction();
  const go=()=>action.run("Reading the job",async()=>{
    const [kind,id]=choice.split(":"),saved=old.data?.find(t=>t.id===Number(id));
    const target=kind==="old"&&saved?saved:await api.post<Target>(root+"/targets",kind==="job"?{job:Number(id),allow_ai:ai}:{...text,allow_ai:ai});
    if(kind!=="old") void old.reload();
    await ready(target);
    return target.notice??undefined;
  });
  if(!jobs.data||!old.data) return <LoadState error={jobs.error||old.error} loading={!(jobs.error||old.error)&&"Loading jobs…"} retry={()=>{void jobs.reload();void old.reload()}}/>;
  const known=old.data.filter(t=>!t.job);
  return <div className="space-y-3"><Pick label="Job" value={choice} change={setChoice}><option value="">Choose a job</option><option value="paste">Paste a job description</option>
      <optgroup label="Open RecruitO jobs">{jobs.data.filter(j=>j.status==="open").map(j=><option key={j.id} value={`job:${j.id}`}>{j.title}{j.company_name?`, ${j.company_name}`:""}</option>)}</optgroup>
      {known.length>0&&<optgroup label="Descriptions you pasted before">{known.map(t=><option key={t.id} value={`old:${t.id}`}>{t.title}{t.company?`, ${t.company}`:""}</option>)}</optgroup>}</Pick>
    {choice==="paste"&&<div className="grid gap-3 sm:grid-cols-2"><label className="block text-sm">Target role<input className={field} name="role" maxLength={200} value={text.title} onChange={e=>setText({...text,title:e.target.value})}/></label><label className="block text-sm">Company, optional<input className={field} maxLength={200} value={text.company} onChange={e=>setText({...text,company:e.target.value})}/></label>
      <label className="block text-sm sm:col-span-2">Job description<textarea className={field} name="description" rows={8} maxLength={20000} value={text.description} onChange={e=>setText({...text,description:e.target.value})}/></label></div>}
    {!choice.startsWith("old")&&<Consent value={ai} change={setAi} what="The job description is sent to find requirements the built-in rules miss. Your resume is not sent."/>}
    <Button className={primary} disabled={!choice||!!action.busy||busy||choice==="paste"&&(text.title.trim().length<2||text.description.trim().length<40)} onClick={()=>void go()}>{button}</Button><ActionState {...action}/></div>;
}

export function JobMatch({versions,job,tailor}:{versions:Version[];job?:number;tailor:(version:number,target:number)=>void}) {
  const usable=versions.filter(v=>v.status==="active");
  const [vid,setVid]=useState(usable[0]?.id??0);
  const [target,setTarget]=useState<Target>();
  const [result,setResult]=useState<Result>();
  const [picked,setPicked]=useState<number[]>([]);
  const [rows,setRows]=useState<Row[]>();
  const action=useAction();
  const check=async(t:Target,version=vid)=>{setTarget(t);setRows(undefined);setResult(await api.post<Result>(root+"/match",{version,target:t.id}))};
  const compare=()=>action.run("Comparing",async()=>{setRows(await api.post<Row[]>(root+"/compare",{versions:picked,target:target!.id}))});
  if(!usable.length) return <section className={panel}>Add a resume first. Then you can compare it with a job.</section>;
  return <div className="space-y-4"><section className={panel+" space-y-3"}><h2 className="text-lg font-semibold">Check a resume against a job</h2><VersionPick versions={versions} value={vid} change={id=>{setVid(id);if(target) void action.run("Checking",()=>check(target,id))}}/>
      <TargetPick job={job} busy={!!action.busy} button="Check match" ready={check}/><ActionState {...action}/></section>
    {result&&target&&<><section className={panel+" space-y-4"}><div className="flex flex-wrap items-center justify-between gap-3"><h2 className="text-lg font-semibold">{result.version.name} for {result.target.title}</h2><Button className={primary} onClick={()=>tailor(result.version.id,target.id)}>Tailor this resume</Button></div>
        <p className={muted}>{result.notice}</p><Report data={result} learning={result.learning}/>
        {result.elsewhere.length>0&&<div className="space-y-2"><h3 className="font-semibold">Evidence you have in RecruitO</h3><p className={muted}>This resume does not show it yet.</p><ul className="space-y-2 text-sm">{result.elsewhere.map(e=><li key={e.requirement+e.skill} className={inset+" !p-3"}><b>{e.skill}</b>: {e.state}. {e.reason}</li>)}</ul></div>}</section>
      {usable.length>1&&<section className={panel+" space-y-3"}><h2 className="text-lg font-semibold">Compare versions for this job</h2><fieldset className="flex flex-wrap gap-4 text-sm"><legend className="sr-only">Versions to compare</legend>{usable.map(v=><label key={v.id} className="flex items-center gap-2"><input type="checkbox" checked={picked.includes(v.id)} disabled={!picked.includes(v.id)&&picked.length>=6} onChange={e=>setPicked(e.target.checked?[...picked,v.id]:picked.filter(x=>x!==v.id))}/>{v.name}</label>)}</fieldset>
        <Button variant="outline" className={quiet} disabled={picked.length<2||!!action.busy} onClick={()=>void compare()}>Compare {plural(picked.length,"version")}</Button>
        {rows&&<div className="overflow-x-auto"><table className="w-full min-w-[34rem] text-left text-sm"><thead><tr>{["Version","Mandatory shown","Preferred shown","ATS check","Similarity","Mandatory missing"].map(h=><th key={h} className="p-2 font-medium">{h}</th>)}</tr></thead><tbody>{rows.map(r=><tr key={r.id} className="border-t border-line align-top"><td className="p-2 font-medium">{r.name}</td><td className="p-2">{r.evidenced} of {r.mandatory}</td><td className="p-2">{r.preferred_evidenced} of {r.preferred}</td><td className="p-2">{r.ats===null?"Not scored":r.ats+"%"}</td><td className="p-2">{r.semantic===null?"No data":r.semantic+"%"}</td><td className="p-2">{r.missing.join(", ")||"None"}</td></tr>)}</tbody></table>
          <p className={muted+" mt-2"}>Ordered by mandatory requirements shown by described work, then preferred ones, then the ATS check.</p></div>}</section>}</>}
  </div>;
}
