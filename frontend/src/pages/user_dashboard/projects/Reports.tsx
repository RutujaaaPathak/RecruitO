import {useState} from "react";
import {Button} from "@/components/ui/button";
import {api} from "../../../lib/api";
import {ActionState,Badge,LoadState,day,download,field,get,inset,muted,panel,primary,useAction,useLoad,type Project} from "./shared";

type Saved<T>={number:number;created:string;version:number;data:T}|null;
type Evaluation={dimensions:{key:string;label:string;source:string;result:string;met:number|null;known:number;checks:{text:string;state:"met"|"unmet"|"unknown";detail:string}[];improve:string[]}[];assessed:number;improve:string[];notice:string;feedback:string|null};
type Item={text:string;status:"evidenced"|"reported"|"planned";evidence:string|null};
type Portfolio={title:string;notice:string;sections:{key:string;label:string;items:Item[]}[]};
const marks={met:"Strong",unmet:"Weak",unknown:""},words={met:"Met",unmet:"Not met",unknown:"Unknown"};
const kinds={evidenced:["Evidence","Strong"],reported:["Not verified","Weak"],planned:["Plan or suggestion",""]} as const;

export function EvaluationView({project}:{project:Project}) {
  const path=`/${project.id}/evaluation`;
  const {data,setData,error,busy,reload}=useLoad(()=>get<Saved<Evaluation>>(path),path);
  const action=useAction();
  const e=data?.data;
  return <div className="space-y-4"><section className={panel+" space-y-3"}><h2 className="text-lg font-semibold">Project evaluation</h2><p className={muted}>Nine areas, each with its checks and source. There is no overall score, and an area without evidence stays "Not assessed".</p>
      <ActionState {...action}/>{data!==undefined&&project.status!=="archived"&&<Button className={primary} disabled={!!action.busy} onClick={()=>void action.run("Evaluating stored evidence",async()=>{setData(await api.post("/projects"+path))})}>{e?"Evaluate again":"Evaluate project"}</Button>}
      {data&&<p className={muted}>Version {data.number} · {day(data.created)}</p>}</section><LoadState error={error} loading={busy&&data===undefined&&"Loading evaluation…"} retry={reload}/>
    {e&&<>{e.feedback&&<section className={panel+" text-sm"}><h3 className="font-semibold">AI advice on these results</h3><p>{e.feedback}</p></section>}
      <div className="grid gap-3 md:grid-cols-2">{e.dimensions.map(d=><article key={d.key} className={panel+" space-y-2 text-sm"}><h3 className="font-semibold">{d.label}</h3><p className="flex flex-wrap gap-2"><Badge tone={d.met===null?"":d.met===d.known?"Strong":"Developing"}>{d.result}</Badge><Badge>{d.source}</Badge></p>
        {d.checks.length>0&&<details><summary className="cursor-pointer font-medium">Checks</summary><ul className="mt-2 space-y-2">{d.checks.map((c,i)=><li key={i}><Badge tone={marks[c.state]}>{words[c.state]}</Badge> {c.text}{c.detail&&<><br/><span className={muted}>{c.detail}</span></>}</li>)}</ul></details>}</article>)}</div>
      {e.improve.length>0&&<section className={panel+" text-sm"}><h3 className="font-semibold">Improve next</h3><ul className="list-disc pl-5">{e.improve.map(i=><li key={i}>{i}</li>)}</ul></section>}<p className="text-sm text-soft">{e.notice}</p></>}
  </div>;
}

export function PortfolioView({project}:{project:Project}) {
  const path=`/${project.id}/portfolio`;
  const {data,setData,error,busy,reload}=useLoad(()=>get<Saved<Portfolio>&{edits:Record<string,string>|null}|null>(path),path);
  const action=useAction();
  const [editing,setEditing]=useState<string>();
  const [text,setText]=useState("");
  const save=(sections:Record<string,string>)=>void action.run("Saving your wording",async()=>{setData(await api.put("/projects"+path,{version:data!.version,sections}));setEditing(undefined);return "Saved."});
  const file=project.title.toLowerCase().replace(/[^a-z0-9]+/g,"-").replace(/^-|-$/g,"")||"project";
  const locked=!!action.busy||project.status==="archived";
  return <div className="space-y-4"><section className={panel+" space-y-3"}><h2 className="text-lg font-semibold">Portfolio and interview material</h2><p className={muted}>Drafted from your stored evidence. Statements without evidence are marked. Your resume and repositories are never changed.</p><ActionState {...action}/>
      <div className="flex flex-wrap gap-2">{data!==undefined&&project.status!=="saved"&&<Button className={primary} disabled={locked} onClick={()=>{if(!data?.edits||window.confirm("Create a new version from current evidence? If something changed, the new version starts without your edits.")) void action.run("Drafting from your evidence",async()=>{setData(await api.post("/projects"+path))})}}>{data?"Update from evidence":"Generate portfolio"}</Button>}
        {project.status==="saved"&&<p className="text-sm">Start the project first.</p>}{data&&<><Button variant="outline" disabled={!!action.busy} onClick={()=>void action.run("Exporting",()=>download(`/projects${path}/docx`,file+".docx"))}>Export DOCX</Button><Button variant="outline" disabled={!!action.busy} onClick={()=>void action.run("Exporting",()=>download(`/projects${path}/md`,file+".md"))}>Export Markdown</Button></>}</div>
      {data&&<p className={muted}>Version {data.number} · {day(data.created)}</p>}</section><LoadState error={error} loading={busy&&data===undefined&&"Loading portfolio…"} retry={reload}/>
    {data?.data.sections.map(s=>{const mine=data.edits?.[s.key];return <section key={s.key} className={panel+" space-y-2 text-sm"}><div className="flex flex-wrap items-center justify-between gap-2"><h3 className="font-semibold">{s.label}</h3>{editing!==s.key&&<Button size="sm" variant="outline" disabled={locked} aria-label={"Edit "+s.label} onClick={()=>{setEditing(s.key);setText(mine??s.items.map(i=>i.text).join("\n"))}}>Edit</Button>}</div>
      {editing===s.key?<><textarea aria-label={"Your wording for "+s.label} className={field} rows={7} maxLength={8000} value={text} onChange={e=>setText(e.target.value)}/><div className="flex flex-wrap gap-2"><Button className={primary} disabled={locked} onClick={()=>save({[s.key]:text})}>Save</Button><Button variant="outline" onClick={()=>setEditing(undefined)}>Cancel</Button></div></>
      :mine?<div className={inset}><p className="whitespace-pre-wrap">{mine}</p><p className={muted+" mt-2"}>Your wording. Not checked. <button type="button" className="underline" disabled={locked} onClick={()=>save({[s.key]:""})}>Restore generated text</button></p></div>
      :<ul className="space-y-2">{s.items.map((i,n)=><li key={n}><Badge tone={kinds[i.status][1]}>{kinds[i.status][0]}</Badge> {i.text}{i.evidence&&<><br/><span className={muted}>{i.evidence}</span></>}</li>)}</ul>}</section>})}
    {data&&<p className="text-sm text-soft">{data.data.notice}</p>}
  </div>;
}
