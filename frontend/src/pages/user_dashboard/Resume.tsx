import { apiDate } from "@/lib/datetime";
import {useRef,useState} from "react";
import {useSearchParams} from "react-router-dom";
import {Button} from "@/components/ui/button";
import {BackButton,PageHeader,Panel,PanelHeader,Tabs,TextLink} from "../../components/system";
import {api} from "../../lib/api";
import {Analysis} from "./resume/Analysis";
import {Builder} from "./resume/Builder";
import {Bullets} from "./resume/Bullets";
import {JobMatch} from "./resume/JobMatch";
import {Preview} from "./resume/Preview";
import {Tailor} from "./resume/Tailor";
import {ActionState,Badge,LoadState,day,download,field,get,muted,origins,panel,plural,primary,quiet,root,useAction,useLoad,type Content,type Detail,type Overview,type Version} from "./resume/shared";

const views=[["versions","My resumes"],["match","Job match"],["tailor","Tailor"],["bullets","Bullet generator"]] as const;
const tabs=[["edit","Edit"],["analysis","Analysis"],["history","History"]] as const;
const leave="You have unsaved changes. Leave without saving?";

export default function Resume() {
  const [params,setParams]=useSearchParams();
  const {data,error,reload}=useLoad(()=>get<Overview>(),"workspace");
  const unsaved=useRef(false);
  const number=(k:string)=>Number(params.get(k))||undefined;
  const go=(next:Record<string,string|number|undefined>)=>{
    if(unsaved.current&&!window.confirm(leave)) return;
    unsaved.current=false;
    void reload();
    setParams(Object.fromEntries(Object.entries(next).filter(([,v])=>v!==undefined).map(([k,v])=>[k,String(v)])));
  };
  const vid=number("version"),view=vid?"versions":params.get("view")??"versions";
  return <div className="max-w-5xl space-y-6 text-ink [overflow-wrap:anywhere]">
    <PageHeader title="Resume" text="Build and check your resume, compare it with a job, and tailor it with evidence you can support."><TextLink to="/dashboard/chatbot">Ask the resume coach</TextLink></PageHeader>
    <Tabs label="Resume sections" items={views} active={view} go={v=>go({view:v})}/>
    {!data&&<><LoadState error={error} loading={!error&&"Loading your resumes…"} retry={reload}/>{error&&<section className={panel}><Upload done={()=>void reload()}/></section>}</>}
    {data&&(vid?<Workspace key={vid} id={vid} tab={params.get("tab")??"edit"} overview={data} go={go} dirty={d=>{unsaved.current=d}} changed={reload}/>:
      view==="match"?<JobMatch key={params.get("job")} versions={data.versions} job={number("job")} tailor={(v,t)=>go({view:"tailor",for:v,target:t})}/>:
      view==="tailor"?<Tailor key={params.get("session")??"new"} versions={data.versions} version={number("for")} target={number("target")} session={number("session")} open={id=>go({view:"tailor",session:id})} done={id=>go({version:id})}/>:
      view==="bullets"?<Bullets versions={data.versions} formats={data.formats}/>:<Mine overview={data} go={go} reload={reload}/>)}
  </div>;
}

function Upload({done}:{done:()=>void}) {
  const file=useRef<HTMLInputElement>(null);
  const action=useAction();
  const send=(f?:File)=>f&&void action.run("Uploading",async()=>{const body=new FormData();body.append("file",f);try {await api.upload("/resume",body);done();return "Resume uploaded. It is now your default resume."} finally {if(file.current) file.current.value=""}});
  return <div className="space-y-2"><Button variant="outline" className={quiet} disabled={!!action.busy} onClick={()=>file.current?.click()}>Upload resume</Button><p className={muted}>PDF, DOCX, DOC or TXT, up to 5 MB.</p>
    <input ref={file} type="file" aria-label="Resume file" accept=".pdf,.doc,.docx,.txt" className="hidden" onChange={e=>send(e.target.files?.[0])}/><ActionState {...action}/></div>;
}

function Mine({overview,go,reload}:{overview:Overview;go:(p:Record<string,string|number|undefined>)=>void;reload:()=>Promise<void>}) {
  const [name,setName]=useState("My resume"),[source,setSource]=useState("profile"),[projects,setProjects]=useState<number[]>([]);
  const mine=useLoad(()=>api.get<{id:number;title:string;status:string}[]>("/projects").catch(()=>[]),"projects");
  const action=useAction();
  const act=(label:string,work:()=>Promise<unknown>)=>void action.run(label,async()=>{await work();await reload()});
  const path=(v:Version)=>`${root}/versions/${v.id}`;
  const done=(mine.data??[]).filter(p=>p.status==="completed"||p.status==="active");
  const card=(v:Version)=><article key={v.id} className="space-y-3 px-5 py-5"><div className="flex flex-wrap items-center gap-2"><h3 className="text-base font-semibold tracking-[-0.01em]">{v.name}</h3>{v.default&&<Badge tone="Strong">Default</Badge>}<Badge>{origins[v.origin]}</Badge></div>
    <p className={muted}>Updated {day(v.updated)} · {plural(v.current,"saved edit")}{v.applications>0&&` · used in ${plural(v.applications,"application")}`}</p>
    <div className="flex flex-wrap gap-2">{v.status==="active"?<><Button size="sm" variant={v.default?"default":"outline"} className={v.default?primary:quiet} aria-label={"Open "+v.name} onClick={()=>go({version:v.id})}>Open</Button>
        {!v.default&&<Button size="sm" variant="outline" className={quiet} disabled={!!action.busy} onClick={()=>act("Saving",()=>api.patch(path(v),{default:true}))}>Make default</Button>}
        <Button size="sm" variant="outline" className={quiet} disabled={!!action.busy} onClick={()=>act("Copying",()=>api.post(path(v)+"/duplicate"))}>Duplicate</Button><Button size="sm" variant="outline" className={quiet} disabled={!!action.busy} onClick={()=>act("Archiving",()=>api.patch(path(v),{status:"archived"}))}>Archive</Button></>:
        <Button size="sm" variant="outline" className={quiet} disabled={!!action.busy} onClick={()=>act("Restoring",()=>api.patch(path(v),{status:"active"}))}>Restore</Button>}
      <Button size="sm" variant="outline" className={quiet} disabled={!!action.busy} aria-label={"Delete "+v.name} onClick={()=>{if(window.confirm(`Delete ${v.name} for good, with all its edits${v.file?" and the uploaded file":""}? Applications you sent keep their own copy.`)) act("Deleting",()=>api.del(path(v)))}}>Delete</Button></div></article>;
  const active=overview.versions.filter(v=>v.status==="active").sort((a,b)=>Number(b.default)-Number(a.default)),old=overview.versions.filter(v=>v.status==="archived");
  return <div className="space-y-6"><ActionState {...action}/>{!active.length&&<p className={panel}>You have no resume yet. Upload one or start a new one below.</p>}{active.length>0&&<Panel aria-label="Your resumes" className="divide-y divide-line">{active.map(card)}</Panel>}
    <Panel aria-labelledby="add"><PanelHeader id="add" title="Add a resume"/><div className="space-y-5 px-5 pb-5 pt-2"><Upload done={()=>void reload()}/>
      <h3 className="border-t border-line pt-4 text-sm font-medium tracking-normal">Or build one here</h3>
      <div className="grid gap-3 sm:grid-cols-2"><label className="block text-sm">Name<input className={field} name="name" maxLength={100} value={name} onChange={e=>setName(e.target.value)}/></label><label className="block text-sm">Start from<select className={field} value={source} onChange={e=>setSource(e.target.value)}><option value="profile">My RecruitO profile</option><option value="blank">An empty page</option></select></label></div>
      {done.length>0&&<fieldset className="space-y-1 text-sm"><legend className="font-medium">Include RecruitO projects</legend>{done.map(p=><label key={p.id} className="flex items-center gap-2"><input type="checkbox" checked={projects.includes(p.id)} onChange={e=>setProjects(e.target.checked?[...projects,p.id].slice(0,10):projects.filter(x=>x!==p.id))}/>{p.title} ({p.status})</label>)}</fieldset>}
      <Button variant={active.length?"outline":"default"} className={active.length?quiet:primary} disabled={!name.trim()||!!action.busy} onClick={()=>void action.run("Creating",async()=>{const v=await api.post<Detail>(root+"/versions",{name,source,projects});go({version:v.id})})}>Build a resume</Button></div></Panel>
    {old.length>0&&<Panel aria-labelledby="archived"><PanelHeader id="archived" title={`Archived (${old.length})`}/><div className="divide-y divide-line">{old.map(card)}</div></Panel>}</div>;
}

function Workspace({id,tab,overview,go,dirty,changed}:{id:number;tab:string;overview:Overview;go:(p:Record<string,string|number|undefined>)=>void;dirty:(d:boolean)=>void;changed:()=>Promise<void>}) {
  const {data,setData,error,reload}=useLoad(()=>get<Detail>("/versions/"+id),`${id}:${tab}`);
  const [name,setName]=useState<string>();
  const [turn,setTurn]=useState(0);
  const action=useAction();
  if(!data) return <LoadState error={error} loading={!error&&"Opening resume…"} retry={reload}/>;
  const path=`${root}/versions/${id}`;
  const file=(kind:"pdf"|"docx")=>void action.run("Preparing "+kind.toUpperCase(),()=>download(`${path}/export?kind=${kind}`,`${data.name}.${kind}`));
  return <><BackButton onClick={()=>go({view:"versions"})}>All resumes</BackButton>
    <section className={panel+" space-y-3"}><div className="flex flex-wrap items-center gap-2"><h2 className="text-lg font-semibold">{data.name}</h2>{data.default&&<Badge tone="Strong">Default</Badge>}<Badge>{origins[data.origin]}</Badge></div>
      <div className="flex flex-wrap gap-2"><Button size="sm" variant="outline" className={quiet} disabled={!!action.busy} onClick={()=>file("pdf")}>Download PDF</Button><Button size="sm" variant="outline" className={quiet} disabled={!!action.busy} onClick={()=>file("docx")}>Download DOCX</Button>
        {data.file&&<Button size="sm" variant="outline" className={quiet} disabled={!!action.busy} onClick={()=>void action.run("Preparing file",()=>download(path+"/original",data.name))}>Original upload</Button>}
        {name===undefined?<Button size="sm" variant="outline" className={quiet} onClick={()=>setName(data.name)}>Rename</Button>:<form className="flex flex-wrap items-end gap-2" onSubmit={e=>{e.preventDefault();void action.run("Renaming",async()=>{const v=await api.patch<Detail>(path,{name});setData({...data,name:v.name});setName(undefined);await changed()})}}><label className="text-sm">New name<input className={field} maxLength={100} required value={name} onChange={e=>setName(e.target.value)}/></label><Button size="sm" className={primary}>Save name</Button></form>}</div>
      <p className={muted}>Downloads use your last saved edit. They have one column, no images and real text, and were tested by reading them back with RecruitO's own parser.</p>
      {data.issues.length>0&&<div className="rounded-lg border border-warn/50 p-3 text-sm"><p className="font-medium">Reading your file</p><ul className="list-disc pl-5">{data.issues.map(i=><li key={i}>{i}</li>)}</ul></div>}<ActionState {...action}/></section>
    <Tabs label="Resume workspace" items={tabs} active={tab} go={t=>go({version:id,tab:t})}/>
    {tab==="edit"&&(data.status==="active"?<Builder key={`${data.current}:${turn}`} version={data} overview={overview} dirty={dirty} saved={v=>{setData(v);setTurn(turn+1);void changed()}}/>:<p className={panel}>This version is archived. Restore it to edit it.</p>)}
    {tab==="analysis"&&<Analysis id={id} current={data.current}/>}{tab==="history"&&<History version={data} overview={overview} restored={v=>{setData(v);void changed()}}/>}</>;
}

function History({version,overview,restored}:{version:Detail;overview:Overview;restored:(v:Detail)=>void}) {
  const [shown,setShown]=useState<{number:number;content:Content}>();
  const action=useAction();
  const path=`${root}/versions/${version.id}`;
  return <section className={panel+" space-y-3"}><h3 className="font-semibold">Saved edits</h3><p className={muted}>Restoring adds a new edit, so nothing is lost.</p><ActionState {...action}/>
    <ol className="space-y-3">{version.history.map(h=><li key={h.number} className="space-y-2 rounded-lg border border-line p-3 text-sm"><p><b>Edit {h.number}</b> · {h.reason} · <span className={muted}>{apiDate(h.created).toLocaleString()}</span></p>
      <div className="flex flex-wrap gap-2"><Button size="sm" variant="outline" className={quiet} aria-label={`View edit ${h.number}`} disabled={!!action.busy} onClick={()=>shown?.number===h.number?setShown(undefined):void action.run("Opening",async()=>{setShown(await api.get(`${path}/revisions/${h.number}`))})}>{shown?.number===h.number?"Hide":"View"}</Button>
        {h.number===version.current?<Badge tone="Strong">Current</Badge>:version.status==="active"&&<Button size="sm" variant="outline" className={quiet} aria-label={`Restore edit ${h.number}`} disabled={!!action.busy} onClick={()=>void action.run("Restoring",async()=>{restored(await api.post<Detail>(path+"/restore",{number:h.number,current:version.current}));return `Edit ${h.number} is restored.`})}>Restore</Button>}</div>
      {shown?.number===h.number&&<Preview content={shown.content} template={version.template} kinds={overview.kinds}/>}</li>)}</ol></section>;
}
