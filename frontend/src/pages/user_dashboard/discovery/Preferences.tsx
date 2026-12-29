import {useState} from "react";
import {Button} from "@/components/ui/button";
import {api} from "../../../lib/api";
import {ActionState,LoadState,Toggles,date,employments,field,get,inset,modes,muted,panel,primary,quiet,root,useAction,useLoad,words,type Employment,type Mode} from "./shared";

type Prefs={roles:string[];locations:string[];modes:Mode[];employment:Employment[];salary:number|null;graduation:number|null;companies:{id:number;name:string}[];personalise:boolean;use_feedback:boolean;alerts:Record<string,boolean>;
  alerts_on:boolean;email:boolean;alert_kinds:Record<string,string>;read:{graduation:number|null;goal:string|null}};
type Signals={personalise:boolean;use_feedback:boolean;resume:{name:string}|null;goal:{role:string}|null;roles:string[];proven:string[];partial:string[];listed:string[];studied:string[];months:number;graduation:number|null;actions:{job:number;title:string;kind:string;at:string}[];notused:string[]};

export function Preferences({changed}:{changed:()=>void}) {
  const {data,error,reload}=useLoad(()=>get<Prefs>("/preferences"),"preferences"),used=useLoad(()=>get<Signals>("/signals"),"signals");
  const [note,setNote]=useState("");
  if(!data) return <LoadState error={error} loading={!error&&"Loading your preferences…"} retry={reload}/>;
  return <div className="space-y-5"><Form key={JSON.stringify(data)} data={data} saved={async()=>{await Promise.all([reload(),used.reload()]);changed();setNote("Preferences saved. Your recommendations now use them.")}}/><ActionState busy="" error="" notice={note}/>{used.data&&<Used data={used.data} reset={async()=>{await used.reload();changed()}}/>}</div>;
}

function Form({data,saved}:{data:Prefs;saved:()=>Promise<void>}) {
  const [p,setP]=useState(data),[roles,setRoles]=useState(data.roles.join(", ")),[places,setPlaces]=useState(data.locations.join(", ")),[find,setFind]=useState("");
  const firms=useLoad(()=>find.trim().length>1?get<{id:number;name:string}[]>("/companies?q="+encodeURIComponent(find.trim())):Promise.resolve([]),"firms"+find);
  const action=useAction();
  const save=()=>void action.run("Saving",async()=>{await api.put(root+"/preferences",{modes:p.modes,employment:p.employment,salary:p.salary,graduation:p.graduation,personalise:p.personalise,use_feedback:p.use_feedback,alerts:p.alerts,alerts_on:p.alerts_on,companies:p.companies.map(c=>c.id),roles:words(roles).slice(0,5),locations:words(places).slice(0,8)});await saved()});
  const number=(k:"salary"|"graduation",label:string,hint:string)=><label className="text-sm font-medium">{label}<input className={field} type="number" min={k==="salary"?0:1980} max={k==="salary"?1e8:2100} value={p[k]??""} placeholder={hint} onChange={e=>setP({...p,[k]:e.target.value===""?null:Number(e.target.value)})}/></label>;
  return <><section className={panel+" space-y-4"}><h2 className="text-lg font-semibold">What you are looking for</h2><p className={muted}>Leave out anything you do not mind. A listing that does not state something is marked, not dropped.</p>
      <div className="grid gap-3 sm:grid-cols-2"><label className="text-sm font-medium">Target roles, separated by commas<input className={field} name="roles" value={roles} placeholder={data.read.goal?`From your roadmap: ${data.read.goal}`:"Data Analyst, Business Analyst"} onChange={e=>setRoles(e.target.value)}/></label><label className="text-sm font-medium">Preferred locations, separated by commas<input className={field} name="locations" value={places} placeholder="Mumbai, Pune" onChange={e=>setPlaces(e.target.value)}/></label>
        {number("salary","Minimum pay in ₹ per month","25000")}{number("graduation","Graduation year",data.read.graduation?`Your resume says ${data.read.graduation}`:"2027")}</div>
      <Toggles label="Work mode" options={modes} value={p.modes} change={v=>setP({...p,modes:v})}/><Toggles label="Employment type" options={employments} value={p.employment} change={v=>setP({...p,employment:v})}/>
      <div className="space-y-2"><label className="block text-sm font-medium">Preferred companies<input className={field} value={find} placeholder="Type at least two letters" onChange={e=>setFind(e.target.value)}/></label>{!!firms.data?.length&&<ul className="flex flex-wrap gap-2">{firms.data.filter(f=>!p.companies.some(c=>c.id===f.id)).map(f=><li key={f.id}><Button size="sm" variant="outline" className={quiet} onClick={()=>{setP({...p,companies:[...p.companies,f]});setFind("")}}>Add {f.name}</Button></li>)}</ul>}
        {p.companies.length>0&&<ul className="flex flex-wrap gap-2">{p.companies.map(c=><li key={c.id}><Button size="sm" variant="outline" className={quiet} aria-label={"Remove "+c.name} onClick={()=>setP({...p,companies:p.companies.filter(x=>x.id!==c.id)})}>{c.name} ×</Button></li>)}</ul>}</div></section>
    <section className={panel+" space-y-3"}><h2 className="text-lg font-semibold">Job alerts</h2><label className="flex items-center gap-2 text-sm font-medium"><input type="checkbox" checked={p.alerts_on} onChange={e=>setP({...p,alerts_on:e.target.checked})}/>Send me job alerts in RecruitO</label>
      <fieldset disabled={!p.alerts_on} className="space-y-1 pl-6 text-sm"><legend className="sr-only">Alert types</legend>{Object.entries(data.alert_kinds).map(([k,label])=><label key={k} className="flex items-center gap-2"><input type="checkbox" checked={!!p.alerts[k]} onChange={e=>setP({...p,alerts:{...p.alerts,[k]:e.target.checked}})}/>{label}</label>)}</fieldset>
      <p className={muted}>{data.email?"Alerts are also sent by email. ":"Alerts are not sent by email. "}<a className="underline" href="/dashboard/settings">Change this in Settings</a></p></section>
    <section className={panel+" space-y-3"}><h2 className="text-lg font-semibold">Your control</h2><label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1" checked={p.personalise} onChange={e=>setP({...p,personalise:e.target.checked})}/><span>Use my resume, skills, projects and results to order jobs. Without this, only the choices above and the date are used.</span></label>
      <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1" checked={p.use_feedback} onChange={e=>setP({...p,use_feedback:e.target.checked})}/><span>Learn from jobs I save, like, apply to or dismiss.</span></label></section>
    <Button className={primary} disabled={!!action.busy} onClick={save}>Save preferences</Button><ActionState {...action}/></>;
}

function Used({data,reset}:{data:Signals;reset:()=>Promise<void>}) {
  const action=useAction();
  const line=(label:string,items:string[])=>items.length>0&&<li><span className="font-medium">{label}:</span> {items.join(", ")}</li>;
  const kinds:Record<string,string>={saved:"Saved",liked:"Liked",disliked:"Fewer like this",applied:"Applied"};
  return <section className={panel+" space-y-3"}><h2 className="text-lg font-semibold">What shapes your recommendations</h2>{!data.personalise&&<p className="text-sm">Personalisation is off, so none of your records are read.</p>}
    <ul className="space-y-1 text-sm">{data.resume&&<li><span className="font-medium">Resume:</span> {data.resume.name} (your default)</li>}{line("Target roles",data.roles)}{line("Checked by RecruitO",data.proven)}{line("Partly shown",data.partial)}{line("Listed by you",data.listed)}{line("Studied in your roadmap",data.studied)}
      {data.resume&&<li><span className="font-medium">Dated work experience:</span> {Math.floor(data.months/12)} years {data.months%12} months</li>}{data.graduation&&<li><span className="font-medium">Graduation year:</span> {data.graduation}</li>}</ul>
    {data.actions.length>0&&<details className="text-sm"><summary className="cursor-pointer font-medium">Your choices ({data.actions.length})</summary><ul className="mt-2 space-y-1">{data.actions.map((a,i)=><li key={i} className={inset+" !p-2"}>{kinds[a.kind]??a.kind}: {a.title} · {date(a.at)}</li>)}</ul></details>}
    {data.notused.map(n=><p key={n} className={muted}>{n}</p>)}
    <Button variant="outline" className={quiet} disabled={!!action.busy} onClick={()=>{if(window.confirm("Remove every like, dislike and not interested choice?")) void action.run("Removing",async()=>{await api.del(root+"/feedback");await reset();return "Your feedback was removed."})}}>Reset my feedback</Button><ActionState {...action}/></section>;
}
