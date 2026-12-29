import {useState} from "react";
import {Button} from "@/components/ui/button";
import {api} from "../../../lib/api";
import {ActionState,Badge,Consent,LoadState,Pick,Proofs,VersionPick,field,get,inset,muted,panel,primary,quiet,root,useAction,useLoad,type Detail,type Overview,type Proof,type Version} from "./shared";

type Evidence={projects:{id:number;title:string;status:string;statements:{text:string;state:"checked"|"unconfirmed";source:string}[]}[];skills:{skill:string;state:string;reason:string}[];facts:{id:number;project:number|null;text:string}[]};
type Draft={text:string;ai:boolean;questions:string[];evidence:Proof[];from?:number};

export function Bullets({versions,formats}:{versions:Version[];formats:Overview["formats"]}) {
  const active=versions.filter(v=>v.status==="active");
  const evidence=useLoad(()=>get<Evidence>("/evidence"),"evidence");
  const [vid,setVid]=useState(active[0]?.id??0);
  const version=useLoad(async()=>vid?get<Detail>("/versions/"+vid):undefined,String(vid));
  const [source,setSource]=useState("resume");
  const [item,setItem]=useState("");
  const [picked,setPicked]=useState<number[]>([]);
  const [format,setFormat]=useState("action");
  const [own,setOwn]=useState({result:"",measure:"",situation:""});
  const [remember,setRemember]=useState(false),[ai,setAi]=useState(false);
  const [drafts,setDrafts]=useState<Draft[]>([]);
  const action=useAction();
  const entries=(version.data?.content.sections??[]).filter(s=>["experience","internships","projects","leadership"].includes(s.kind)).flatMap(s=>s.items);
  const entry=entries.find(i=>i.id===item),project=evidence.data?.projects.find(p=>"project:"+p.id===source);
  const reset=()=>{setPicked([]);setDrafts([])};
  const rows=project?project.statements.map(s=>({text:s.text,note:s.source,off:s.state!=="checked"})):(entry?.bullets??[]).map(b=>({text:b,note:"",off:false}));
  const create=()=>action.run("Writing drafts",async()=>{
    const r=await api.post<{drafts:Draft[];notice:string|null}>(root+"/bullets",{format,...own,remember,allow_ai:ai,...(project?{project:project.id,statements:picked}:{version:vid,item,bullets:picked})});
    setDrafts(r.drafts.map((d,n)=>({...d,from:project?undefined:[...picked][n]})));
    if(remember) void evidence.reload();
    return r.notice??undefined;
  });
  /** Replaces the bullet it came from, or adds it to the chosen entry. Saved as a new edit that can be undone. */
  const add=(d:Draft,replace:boolean)=>action.run("Adding to resume",async()=>{
    const v=version.data!,content={...v.content,sections:v.content.sections.map(s=>({...s,items:s.items.map(i=>i.id!==item?i:{...i,bullets:replace?i.bullets.map((b,n)=>n===d.from?d.text.trim():b):[...i.bullets,d.text.trim()]})}))};
    version.setData(await api.put<Detail>(`${root}/versions/${v.id}`,{content,current:v.current,reason:replace?"Reworded a bullet":"Added a bullet"}));
    setDrafts(drafts.filter(x=>x!==d));
    return `Saved in ${v.name}. You can restore the earlier text from its history.`;
  });
  if(!active.length) return <section className={panel}>Create or upload a resume first. Then you can write bullet points for it.</section>;
  if(!evidence.data||!version.data) return <LoadState error={evidence.error||version.error} loading={!(evidence.error||version.error)&&"Loading your evidence…"} retry={()=>{void evidence.reload();void version.reload()}}/>;
  return <div className="space-y-4"><section className={panel+" space-y-4"}><h2 className="text-lg font-semibold">Write a bullet from evidence</h2><p className={muted}>Drafts use only what you choose and what you type here. Results are never invented.</p>
      <div className="grid gap-3 sm:grid-cols-2"><VersionPick versions={versions} value={vid} change={id=>{setVid(id);setItem("");reset()}}/><Pick label="Resume entry" value={item} change={v=>{setItem(v);reset()}}><option value="">Choose an entry</option>{entries.map(i=><option key={i.id} value={i.id}>{i.title||"Untitled entry"}</option>)}</Pick>
        <Pick label="Evidence from" value={source} change={v=>{setSource(v);reset()}}><option value="resume">Bullets of this entry</option>{evidence.data.projects.map(p=><option key={p.id} value={"project:"+p.id}>RecruitO project: {p.title} ({p.status})</option>)}</Pick>
        <Pick label="Format" value={format} change={setFormat}>{Object.entries(formats).map(([k,l])=><option key={k} value={k}>{l}</option>)}</Pick></div>
      <fieldset className="space-y-2 text-sm"><legend className="font-medium">Evidence to use</legend>{!rows.length&&<p className={muted}>{project?"This project has no reviewed evidence yet. Connect its repository in Projects.":"Choose an entry that has bullet points."}</p>}
        {rows.map((r,n)=><label key={n} className="flex items-start gap-2"><input type="checkbox" className="mt-1" disabled={r.off} checked={picked.includes(n)} onChange={e=>setPicked(e.target.checked?[...picked,n].sort((a,b)=>a-b):picked.filter(x=>x!==n))}/><span>{r.text} {r.note&&<span className={muted}>{r.note}</span>} {r.off&&<Badge>Your part is not confirmed</Badge>}</span></label>)}</fieldset>
      <div className="grid gap-3 sm:grid-cols-2"><label className="block text-sm">Result you can support, optional<input className={field} name="result" maxLength={400} value={own.result} onChange={e=>setOwn({...own,result:e.target.value})}/></label><label className="block text-sm">How it was measured, optional<input className={field} name="measure" maxLength={400} value={own.measure} onChange={e=>setOwn({...own,measure:e.target.value})}/></label>
        {format==="star"&&<label className="block text-sm sm:col-span-2">Situation<input className={field} name="situation" maxLength={400} value={own.situation} onChange={e=>setOwn({...own,situation:e.target.value})}/></label>}</div>
      {own.result&&<label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1" checked={remember} onChange={e=>setRemember(e.target.checked)}/>This result is true. Save it as my own statement for later.</label>}
      <Consent value={ai} change={setAi} what="Only the chosen evidence and the text above are sent."/><Button className={primary} disabled={!picked.length||!!action.busy} onClick={()=>void create()}>Create drafts</Button><ActionState {...action}/></section>
    {drafts.map((d,n)=><section key={n} className={panel+" space-y-3"}><label className="block text-sm font-medium">Draft {n+1}{d.ai?", AI wording":""}<textarea className={field} rows={3} maxLength={1200} value={d.text} onChange={e=>setDrafts(drafts.map((x,k)=>k===n?{...x,text:e.target.value}:x))}/></label>
      {d.questions.length>0&&<ul className="list-disc pl-5 text-sm">{d.questions.map(q=><li key={q}>{q}</li>)}</ul>}<Proofs items={d.evidence}/>
      <div className="flex flex-wrap gap-2">{d.from!==undefined&&<Button size="sm" className={primary} disabled={!!action.busy||!d.text.trim()} onClick={()=>void add(d,true)}>Replace the original bullet</Button>}<Button size="sm" variant="outline" className={quiet} disabled={!entry||!!action.busy||!d.text.trim()} onClick={()=>void add(d,false)}>Add to {entry?.title||"the chosen entry"}</Button></div></section>)}
    {evidence.data.facts.length>0&&<section className={panel+" space-y-2"}><h2 className="font-semibold">Results you confirmed</h2><ul className="space-y-2 text-sm">{evidence.data.facts.map(f=><li key={f.id} className={inset+" flex flex-wrap items-center justify-between gap-2 !p-3"}><span>{f.text}</span><Button size="sm" variant="outline" className={quiet} aria-label={"Remove "+f.text} disabled={!!action.busy} onClick={()=>void action.run("Removing",async()=>{await api.del(`${root}/facts/${f.id}`);await evidence.reload()})}>Remove</Button></li>)}</ul></section>}
  </div>;
}
