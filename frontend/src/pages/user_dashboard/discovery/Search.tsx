import {X} from "lucide-react";
import {useEffect,useState,type FormEvent} from "react";
import {Button} from "@/components/ui/button";
import {api} from "../../../lib/api";
import {Consent} from "../resume/shared";
import {ActionState,Cards,Pages,Toggles,employments,field,get,inset,modes,muted,noFilters,panel,plural,primary,quiet,root,useAction,useLoad,words,type Actions,type Chip,type Filters,type Job} from "./shared";

type Result={query:string;filters:Filters;reading:Chip[];notes:string[];method:"rules"|"rules+ai"|"chosen";semantic:boolean;total:number;unstated:number;page:number;size:number;jobs:Job[]};
type Stored={id:number;name:string;query:string;filters:Filters;alert:boolean;reading:Chip[]};
const example="Remote data analyst internships for a 2027 graduate with Python and SQL paying at least ₹15,000 per month";
const without=(f:Filters,c:Chip):Filters=>c.value!==undefined?{...f,[c.key]:(f[c.key] as string[]).filter(v=>v!==c.value)}:{...f,[c.key]:null};

export function Search({internships,actions,version}:{internships:boolean;actions:Actions;version:number}) {
  const [query,setQuery]=useState(""),[ai,setAi]=useState(false),[data,setData]=useState<Result>(),[name,setName]=useState("");
  const stored=useLoad(()=>get<Stored[]>("/searches"),"searches");
  const action=useAction();
  const run=(q:string,filters:Filters|null,page=1)=>void action.run("Searching",async()=>{
    const send=(f:Filters|null)=>api.post<Result>(root+"/search",{query:q,filters:f,allow_ai:ai&&!f,page});
    let r=await send(filters);
    // The Internships page only ever searches internships.
    if(internships&&!filters&&!(r.filters.employment.length===1&&r.filters.employment[0]==="internship")) r={...await send({...r.filters,employment:["internship"]}),notes:r.notes};
    setData(r);setQuery(q);
  });
  useEffect(()=>{if(version&&data) run(data.query,data.filters,data.page)},[version]);     // eslint-disable-line react-hooks/exhaustive-deps
  const submit=(e:FormEvent)=>{e.preventDefault();if(query.trim()) run(query.trim(),null)};
  const match=data?.jobs.filter(j=>j.group==="match")??[],maybe=data?.jobs.filter(j=>j.group==="unstated")??[];
  return <div className="space-y-4"><form onSubmit={submit} className={panel+" space-y-3"}><label className="block text-sm font-medium">Describe the {internships?"internship":"job"} you want<input className={field} name="query" maxLength={400} value={query} onChange={e=>setQuery(e.target.value)} placeholder={example}/></label>
      <div className="flex flex-wrap gap-2"><Button type="submit" className={primary} disabled={!query.trim()||!!action.busy}>Search</Button><Button type="button" variant="outline" className={quiet} onClick={()=>setQuery(example)}>Use an example</Button></div>
      <Consent value={ai} change={setAi} what="Only this sentence is sent, to help read it."/></form><ActionState {...action}/>
    {data&&<><section className={panel+" space-y-3"}><h2 className="font-semibold">How your search was read</h2>{data.reading.length?<ul className="flex flex-wrap gap-2">{data.reading.map(c=><li key={c.key+c.text}><button type="button" className="flex items-center gap-1 rounded-full border border-line-strong px-3 py-1 text-sm" aria-label={"Remove "+c.text} disabled={internships&&c.key==="employment"} onClick={()=>run(data.query,without(data.filters,c))}>{c.text}{!(internships&&c.key==="employment")&&<X size={14}/>}</button></li>)}</ul>:<p className={muted}>No filter was recognized, so every open listing is shown.</p>}
        {data.notes.map(n=><p key={n} className="text-sm">{n}</p>)}<Edit key={JSON.stringify(data.filters)} filters={data.filters} internships={internships} apply={f=>run(data.query,f)}/>
        <div className="flex flex-wrap items-end gap-2"><label className="text-sm font-medium">Save this search as<input className={field} name="searchname" maxLength={80} value={name} onChange={e=>setName(e.target.value)}/></label>
          <Button variant="outline" className={quiet} disabled={!name.trim()||!!action.busy} onClick={()=>void action.run("Saving",async()=>{await api.post(root+"/searches",{name:name.trim(),query:data.query,filters:data.filters,alert:false});setName("");await stored.reload();return "Search saved."})}>Save search</Button></div></section>
      <h2 className="text-lg font-semibold text-ink">{plural(data.total,"listing")} match{data.total===1?"es":""} everything you asked for</h2>{!data.semantic&&data.reading.length>0&&<p className="text-sm text-soft">The language model was not used for this search, so only names and words were compared.</p>}
      <Cards jobs={match} actions={actions}/>
      {maybe.length>0&&<><h2 className="text-lg font-semibold text-ink">Possible matches with missing information ({data.unstated})</h2><p className="text-sm text-soft">These listings do not say something you asked for. Ask the employer before you decide.</p><Cards jobs={maybe} actions={actions}/></>}
      {data.total+data.unstated===0&&<p className={panel}>No open listing fits. Remove a filter above to see more.</p>}<Pages page={data.page} size={data.size} total={data.total+data.unstated} go={p=>run(data.query,data.filters,p)}/></>}
    {!!stored.data?.length&&<section className={panel+" space-y-3"}><h2 className="font-semibold">Saved searches</h2><ul className="space-y-2">{stored.data.map(s=><li key={s.id} className={inset+" flex flex-wrap items-center justify-between gap-3"}><div><p className="font-medium">{s.name}</p><p className={muted}>{s.reading.map(c=>c.text).join(" · ")||"All listings"}</p></div>
      <div className="flex flex-wrap items-center gap-3"><label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={s.alert} onChange={e=>{const alert=e.target.checked;void action.run("Saving",async()=>{await api.patch(`${root}/searches/${s.id}`,{alert});await stored.reload();return alert?"You will be told about new matches if job alerts are on.":"Alerts for this search are off."})}}/>Alert me</label>
        <Button size="sm" variant="outline" className={quiet} aria-label={"Run "+s.name} onClick={()=>run(s.query,s.filters)}>Run</Button><Button size="sm" variant="outline" className={quiet} aria-label={"Delete search "+s.name} onClick={()=>void action.run("Deleting",async()=>{await api.del(`${root}/searches/${s.id}`);await stored.reload()})}>Delete</Button></div></li>)}</ul></section>}
  </div>;
}

function Edit({filters,internships,apply}:{filters:Filters;internships:boolean;apply:(f:Filters)=>void}) {
  const [f,setF]=useState({...noFilters,...filters}),[skills,setSkills]=useState(filters.skills.join(", ")),[places,setPlaces]=useState(filters.locations.join(", "));
  const number=(k:"salary"|"experience"|"graduation",label:string,max:number)=><label className="text-sm font-medium">{label}<input className={field} type="number" min={0} max={max} value={f[k]??""} onChange={e=>setF({...f,[k]:e.target.value===""?null:Number(e.target.value)})}/></label>;
  return <details><summary className="cursor-pointer text-sm font-medium">Edit filters</summary><div className="mt-3 space-y-3"><div className="grid gap-3 sm:grid-cols-3">
      <label className="text-sm font-medium">Role<input className={field} maxLength={80} value={f.role??""} onChange={e=>setF({...f,role:e.target.value||null})}/></label>
      <label className="text-sm font-medium">Skills, separated by commas<input className={field} value={skills} onChange={e=>setSkills(e.target.value)}/></label><label className="text-sm font-medium">Locations, separated by commas<input className={field} value={places} onChange={e=>setPlaces(e.target.value)}/></label>
      {number("salary","Minimum pay in ₹ per month",1e8)}{number("experience","Your years of experience",50)}{number("graduation","Graduation year",2100)}</div>
    <Toggles label="Work mode" options={modes} value={f.modes} change={v=>setF({...f,modes:v})}/>{!internships&&<Toggles label="Employment type" options={employments} value={f.employment} change={v=>setF({...f,employment:v})}/>}
    <Button className={primary} onClick={()=>apply({...f,role:f.role?.trim()||null,skills:words(skills).slice(0,15),locations:words(places).slice(0,5)})}>Apply filters</Button></div></details>;
}
