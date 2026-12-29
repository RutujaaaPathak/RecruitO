import {useState} from "react";
import {Button} from "@/components/ui/button";
import {api} from "../../../lib/api";
import {ActionState,Cards,LoadState,Pick,field,get,inset,muted,panel,quiet,root,useAction,useFresh,type Actions,type Job} from "./shared";

type Mine={jobs:Job[];collections:{id:number;name:string;jobs:number}[]};
type Gone={jobs:{id:number;title:string;verdict:string;reason:string|null}[];companies:{id:number;name:string}[]};

export function Saved({actions,version}:{actions:Actions;version:number}) {
  const mine=useFresh(()=>get<Mine>("/saved"),"saved",version),seen=useFresh(()=>get<{jobs:Job[]}>("/recent"),"recent",version),gone=useFresh(()=>get<Gone>("/dismissed"),"gone",version);
  const [only,setOnly]=useState(""),[name,setName]=useState("");
  const action=useAction();
  const act=(label:string,work:()=>Promise<unknown>)=>void action.run(label,async()=>{await work();await Promise.all([mine.reload(),seen.reload(),gone.reload()])});
  const chosen=mine.data?.collections.find(c=>String(c.id)===only);
  const jobs=mine.data?.jobs.filter(j=>!only||(only==="none"?j.collection===null:String(j.collection)===only))??[];
  if(!mine.data) return <LoadState error={mine.error} loading={!mine.error&&"Loading saved jobs…"} retry={mine.reload}/>;
  return <div className="space-y-5"><section className={panel+" space-y-3"}><div className="flex flex-wrap items-end gap-3"><Pick label="Collection" value={only} change={setOnly}><option value="">All saved jobs ({mine.data.jobs.length})</option><option value="none">Without a collection</option>{mine.data.collections.map(c=><option key={c.id} value={c.id}>{c.name} ({c.jobs})</option>)}</Pick>
      <label className="text-sm font-medium">New collection<input className={field} name="collection" maxLength={60} value={name} onChange={e=>setName(e.target.value)}/></label><Button variant="outline" className={quiet} disabled={!name.trim()||!!action.busy} onClick={()=>act("Creating",async()=>{await api.post(root+"/collections",{name:name.trim()});setName("")})}>Create</Button>
      {chosen&&<Button variant="outline" className={quiet} onClick={()=>{if(window.confirm(`Delete the collection ${chosen.name}? Its jobs stay saved.`)) act("Deleting",async()=>{await api.del(`${root}/collections/${chosen.id}`);setOnly("")})}}>Delete {chosen.name}</Button>}</div><ActionState {...action}/></section>
    {!jobs.length&&<p className={panel}>{mine.data.jobs.length?"This collection is empty.":"You have not saved a job yet. Use Save on any listing."}</p>}
    <Cards jobs={jobs} actions={actions} lead extra={j=><Note job={j} collections={mine.data!.collections} save={v=>act("Saving",()=>api.put(`${root}/saved/${j.id}`,v))}/>}/>
    {!!seen.data?.jobs.length&&<section className="space-y-3"><div className="flex flex-wrap items-center justify-between gap-2"><h2 className="text-lg font-semibold text-ink">Recently viewed</h2><Button size="sm" variant="outline" className={quiet} onClick={()=>act("Clearing",()=>api.del(root+"/recent"))}>Clear history</Button></div><Cards jobs={seen.data.jobs.slice(0,6)} actions={actions}/></section>}
    {gone.data&&gone.data.jobs.length+gone.data.companies.length>0&&<section className={panel+" space-y-2"}><h2 className="font-semibold">Hidden by you</h2><ul className="space-y-2 text-sm">{gone.data.companies.map(c=><li key={"c"+c.id} className={inset+" !p-3 flex flex-wrap items-center justify-between gap-2"}><span>{c.name} <span className={muted}>(company)</span></span><Button size="sm" variant="outline" className={quiet} aria-label={"Show "+c.name} onClick={()=>act("Restoring",()=>api.del(`${root}/hidden/${c.id}`))}>Show again</Button></li>)}
      {gone.data.jobs.map(j=><li key={j.id} className={inset+" !p-3 flex flex-wrap items-center justify-between gap-2"}><span>{j.title} <span className={muted}>({j.verdict==="bad"?"fewer like this":"not interested"})</span></span><Button size="sm" variant="outline" className={quiet} aria-label={"Show "+j.title} onClick={()=>act("Restoring",()=>api.del(`${root}/feedback/${j.id}`))}>Show again</Button></li>)}</ul></section>}
  </div>;
}

function Note({job,collections,save}:{job:Job;collections:Mine["collections"];save:(v:{collection?:number|null;note?:string})=>void}) {
  const [note,setNote]=useState(job.note??"");
  return <div className="grid gap-2 sm:grid-cols-2"><label className="text-sm font-medium">Collection<select className={field} aria-label={"Collection of "+job.title} value={job.collection??""} onChange={e=>save({collection:Number(e.target.value)||null})}><option value="">None</option>{collections.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
    <label className="text-sm font-medium">Note<input className={field} aria-label={"Note on "+job.title} maxLength={500} value={note} onChange={e=>setNote(e.target.value)} onBlur={()=>{if(note.trim()!==(job.note??"")) save({note:note.trim()})}}/></label></div>;
}
