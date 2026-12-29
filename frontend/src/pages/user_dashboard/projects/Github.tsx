import {useState,type FormEvent} from "react";
import {Button} from "@/components/ui/button";
import {api} from "../../../lib/api";
import {ActionState,Badge,LoadState,day,field,get,inset,lines,muted,panel,primary,source,useAction,useLoad,usePoll,type Job} from "./shared";

type Status={connected:boolean;login:string|null;verified:string|null;token:boolean;pending:{login:string;expires:string}|null};
type Repo={id:number;name:string;project:number|null;fork:boolean;store_code:boolean;ai_code:boolean;meta:{description:string;language:string|null};
  analysis:{id:number;status:"queued"|"running"|"ready"|"failed";commit:string|null;error:string|null;created:string;job:Job}|null};
type Available={more:boolean;items:{github:number;name:string;description:string;language:string|null;fork:boolean;archived:boolean;pushed:string|null;selected:number|null}[]};
type Evidence={id:number;capability:string;level:number;path:string;start:number;end:number;symbol:string|null;commit:string;attribution:string;note:string};
type Result={repository:string;status:string;commit:string|null;created:string;finished:string|null;evidence:Evidence[];summary:{capabilities:Record<string,{level:number;label:string;files:number}>;languages:Record<string,number>;tests:number;test_files:string[];
  tested_files:number;functions:number;documented:number;unused:string[];issues:{note:string;path:string;line:number}[];readme:{setup:boolean;limits:boolean}|null;files:number;analyzed:number;reused:number;read:number;skipped:Record<string,number>;unread:Record<string,number>;truncated:boolean;
  hardest:{name:string;path:string;line:number;value:number}[];contribution:{commits:number;more:boolean;share:number|null;people:number;active:number;first:string|null;last:string|null;notes:string[]}}|null};
export const levels=["","Mentioned","Declared","Imported","Used","Implemented","Implemented with tests"];
const people:Record<string,string>={candidate:"Changed in your commits",sole:"You are the only visible contributor",unknown:"Authorship not established"};

export function Github({project,projects,changed}:{project?:number;projects:{id:number;title:string}[];changed?:()=>Promise<void>}) {
  const status=useLoad(()=>get<Status>("/github"),"github");
  const repos=useLoad(()=>get<Repo[]>("/github/repositories"),"repositories");
  const action=useAction();
  const reload=async()=>{await Promise.all([status.reload(),repos.reload()]);await changed?.()};
  const working=!!repos.data?.some(r=>r.analysis&&["queued","running"].includes(r.analysis.status));
  usePoll(working,async()=>{await repos.reload();await changed?.()});
  const shown=repos.data?.filter(r=>!project||r.project===project)??[];
  const other=project?repos.data?.filter(r=>r.project!==project)??[]:[];
  return <div className="space-y-4">
    <LoadState error={status.error||repos.error} loading={!status.data&&"Loading GitHub connection…"} retry={()=>void reload()}/>
    {status.data&&!status.data.connected&&<Connect status={status.data} done={reload}/>}
    {status.data?.connected&&<section className={panel+" space-y-3"}><div className="flex flex-wrap items-center justify-between gap-2"><div><h2 className="font-semibold">GitHub profile {status.data.login}</h2><p className={muted}>Ownership checked on {day(status.data.verified!)}. Read-only access to public repositories.{status.data.token?"":" Without a server token, GitHub allows about 60 requests per hour."}</p></div>
      <Button variant="outline" disabled={!!action.busy} onClick={()=>{if(window.confirm("Disconnect GitHub? Selected repositories, stored excerpts, analyses and repository evidence will be deleted. Your project submissions stay. Nothing on GitHub changes."))
        void action.run("Disconnecting",async()=>{await api.del("/projects/github");await reload();return "Disconnected. Repository data was deleted."})}}>Disconnect</Button></div>
      <ActionState {...action}/><Chooser project={project} done={reload}/></section>}
    {status.data?.connected&&repos.data&&!shown.length&&<p className="text-sm text-soft">{project?"No repository is linked to this project yet.":"No repositories selected yet."}</p>}
    {other.length>0&&<label className={panel+" block text-sm"}>Link a repository you already selected<select className={field} value="" disabled={!!action.busy} onChange={e=>{const id=e.target.value;if(id) void action.run("Linking repository",async()=>{await api.patch("/projects/github/repositories/"+id,{project});await reload()})}}><option value="">Choose…</option>{other.map(r=><option key={r.id} value={r.id}>{r.name}</option>)}</select></label>}
    {shown.map(r=><Repository key={r.id} repo={r} projects={projects} reload={reload}/>)}
  </div>;
}

function Connect({status,done}:{status:Status;done:()=>Promise<void>}) {
  const action=useAction();
  const [code,setCode]=useState<{login:string;code:string;expires:string}>();
  const request=(e:FormEvent<HTMLFormElement>)=>{e.preventDefault();const login=String(new FormData(e.currentTarget).get("login"));void action.run("Creating a code",async()=>{setCode(await api.post("/projects/github/challenge",{login}))})};
  return <section className={panel+" space-y-3 text-sm"}><h2 className="text-lg font-semibold">Connect GitHub (optional)</h2>
    <p>RecruitO reads public repositories you choose and never changes anything on GitHub. You can also show your skills with code snippets, explanations, assessments and a technical viva.</p>
    <form onSubmit={request} className="flex flex-wrap items-end gap-2"><label className="min-w-0 flex-1 basis-52">GitHub username<input name="login" required maxLength={40} autoComplete="off" defaultValue={status.pending?.login} className={field}/></label><Button type="submit" className={primary} disabled={!!action.busy}>Get code</Button></form>
    {code&&<div className={inset+" space-y-2"}><p>1. Add this code to the public bio of <strong>{code.login}</strong>. You can remove it afterwards.</p><p><code className="select-all rounded bg-sunken px-2 py-1 font-mono text-ink">{code.code}</code> <Button size="sm" variant="outline" onClick={()=>void navigator.clipboard.writeText(code.code)}>Copy</Button></p>
      <p>2. Save your bio, then check it here. The code works once and expires at {new Date(code.expires).toLocaleTimeString([],{hour:"2-digit",minute:"2-digit"})}.</p></div>}
    {(code||status.pending)&&<Button className={primary} disabled={!!action.busy} onClick={()=>void action.run("Reading your public bio",async()=>{await api.post("/projects/github/verify");await done()})}>Check my bio</Button>}
    <ActionState {...action}/></section>;
}

function Chooser({project,done}:{project?:number;done:()=>Promise<void>}) {
  const [shown,setShown]=useState(false);
  const {data,error,busy,reload}=useLoad(()=>shown?get<Available>("/github/available"):Promise.resolve(undefined),String(shown));
  const [store,setStore]=useState(false);
  const [filter,setFilter]=useState("");
  const action=useAction();
  return <div className="space-y-3 text-sm"><Button variant="outline" aria-expanded={shown} onClick={()=>setShown(!shown)}>{shown?"Close repository list":"Select a repository"}</Button>
    {shown&&<><label className="flex items-start gap-2"><input type="checkbox" className="mt-1" checked={store} onChange={e=>setStore(e.target.checked)}/><span>Store code excerpts of repositories I select now, so the mentor can find and cite functions. Without this, only file locations and findings are stored. You can change it later.</span></label>
      <LoadState error={error} loading={busy&&!data&&"Reading your public repositories…"} retry={reload}/><ActionState {...action}/>
      {data&&<><label className="block">Filter<input className={field+" sm:max-w-xs"} value={filter} onChange={e=>setFilter(e.target.value)}/></label>{!data.items.length&&<p>This profile has no public repositories.</p>}
        <ul className="max-h-96 space-y-2 overflow-auto">{data.items.filter(r=>r.name.toLowerCase().includes(filter.toLowerCase())).map(r=><li key={r.github} className={inset+" flex flex-wrap items-center justify-between gap-2"}><div className="min-w-0"><p className="font-medium">{r.name} {r.fork&&<Badge>Fork</Badge>} {r.archived&&<Badge>Archived</Badge>}</p><p>{r.description}</p><p className={muted}>{r.language??"No main language"}{r.pushed&&` · Updated ${day(r.pushed)}`}</p></div>
          {r.selected?<Badge tone="Strong">Selected</Badge>:<Button size="sm" className={primary} disabled={!!action.busy} onClick={()=>void action.run("Selecting repository",async()=>{const x=await api.post<{id:number}>("/projects/github/repositories",{github:r.github,project:project??null,store_code:store});await api.post(`/projects/github/repositories/${x.id}/analyze`);await done();setShown(false)})}>Select and analyze</Button>}</li>)}</ul>{data.more&&<p>Only the 300 most recently updated repositories are listed.</p>}</>}</>}</div>;
}

function Repository({repo,projects,reload}:{repo:Repo;projects:{id:number;title:string}[];reload:()=>Promise<void>}) {
  const action=useAction();
  const [open,setOpen]=useState(false);
  const base="/projects/github/repositories/"+repo.id;
  const a=repo.analysis,working=!!a&&["queued","running"].includes(a.status);
  const change=(body:object)=>void action.run("Saving",async()=>{await api.patch(base,body);await reload()});
  return <article className={panel+" space-y-3"}><div className="flex flex-wrap items-center gap-2"><h2 className="font-semibold"><a className="underline" href={"https://github.com/"+repo.name} target="_blank" rel="noreferrer">{repo.name}</a></h2>{repo.fork&&<Badge>Fork</Badge>}
      {a?.status==="ready"&&<Badge tone="Strong">Analyzed {day(a.created)}</Badge>}{a?.status==="failed"&&<Badge tone="Weak">Analysis failed</Badge>}</div>
    <p className="text-sm">{repo.meta.description}</p>
    {working&&<div role="status" className="text-sm"><p>{a.job?.stage??"Waiting to start"}{a.job?.status==="queued"&&a.job.error&&`. ${a.job.error} It continues automatically after ${new Date(a.job.due).toLocaleTimeString([],{hour:"2-digit",minute:"2-digit"})}.`}</p>
      <progress className="w-full" aria-label="Analysis progress" max={a.job?.total||6} value={a.job?.done??0}/></div>}
    {a?.status==="failed"&&<p role="alert" className="text-sm">{a.error}</p>}
    <div className="grid gap-3 text-sm sm:grid-cols-2"><label>Project<select className={field} value={repo.project??""} disabled={!!action.busy} onChange={e=>change({project:e.target.value?+e.target.value:null})}><option value="">Not linked</option>{projects.map(p=><option key={p.id} value={p.id}>{p.title}</option>)}</select></label>
      <div className="space-y-2"><label className="flex items-start gap-2"><input type="checkbox" className="mt-1" checked={repo.store_code} disabled={!!action.busy} onChange={e=>change({store_code:e.target.checked})}/><span>Store code excerpts for mentor search{repo.store_code?"":". Analyze again after turning this on"}</span></label>
        <label className="flex items-start gap-2"><input type="checkbox" className="mt-1" checked={repo.ai_code} disabled={!!action.busy} onChange={e=>{if(!e.target.checked||window.confirm("Allow short code excerpts from this repository to be sent to the configured AI provider when you ask the mentor?")) change({ai_code:e.target.checked})}}/><span>Allow excerpts to be sent to the AI provider</span></label></div></div>
    <ActionState {...action}/>
    <div className="flex flex-wrap gap-2"><Button className={primary} disabled={working||!!action.busy} onClick={()=>void action.run("Starting analysis",async()=>{await api.post(base+"/analyze");await reload()})}>{a?"Refresh analysis":"Analyze"}</Button>
      {a&&<Button variant="outline" aria-expanded={open} onClick={()=>setOpen(!open)}>{open?"Hide":"Show"} analysis</Button>}
      {a&&<Button variant="outline" disabled={!!action.busy} onClick={()=>{if(window.confirm("Delete the stored analysis, excerpts and evidence of this repository? The selection stays.")) void action.run("Deleting",async()=>{await api.del(base+"/analysis");await reload();return "Stored analysis deleted."})}}>Delete analysis</Button>}
      <Button variant="outline" disabled={!!action.busy} onClick={()=>{if(window.confirm(`Remove ${repo.name} from RecruitO and delete its evidence? The GitHub repository is not changed.`)) void action.run("Removing",async()=>{await api.del(base);await reload()})}}>Remove</Button></div>
    {open&&a&&<Analysis id={repo.id} version={a.id+a.status}/>}
  </article>;
}

function Analysis({id,version}:{id:number;version:string}) {
  const [run,setRun]=useState<number>();
  const {data,error,reload}=useLoad(()=>get<Result>(`/github/repositories/${id}/analysis${run?"?run="+run:""}`),`${id}-${version}-${run}`);
  const past=useLoad(()=>get<{id:number;status:string;commit:string|null;created:string}[]>(`/github/repositories/${id}/runs`),`${id}-${version}`);
  const s=data?.summary;
  return <div className="space-y-4 border-t border-line pt-4 text-sm"><LoadState error={error} loading={!data&&"Loading analysis…"} retry={reload}/>
    {!!past.data&&past.data.length>1&&<label className="block">Analysis history<select className={field+" sm:max-w-md"} value={run??past.data[0].id} onChange={e=>setRun(+e.target.value)}>{past.data.map(r=><option key={r.id} value={r.id}>{new Date(r.created).toLocaleString()} · {r.commit?.slice(0,10)??r.status}</option>)}</select></label>}
    {data&&!s&&<p>No finished analysis yet.</p>}
    {data&&s&&<><p>Commit <code>{data.commit?.slice(0,10)}</code> · {s.analyzed} of {s.files} files analyzed ({s.read} read now, {s.reused} unchanged) · {Object.entries(s.languages).map(([l,n])=>`${l} ${n}`).join(", ")}</p>
      {(s.truncated||Object.keys(s.skipped).length>0)&&<p className={muted}>Not analyzed: {Object.entries(s.skipped).map(([k,n])=>`${n} ${k}`).join(", ")}{s.truncated&&". GitHub returned an incomplete file list."}</p>}
      <div className={inset}><h3 className="font-semibold">Your contribution</h3><p>{s.contribution.commits}{s.contribution.more&&"+"} commits linked to your username{s.contribution.first&&`, from ${s.contribution.first} to ${s.contribution.last}, active in ${s.contribution.active} month${s.contribution.active===1?"":"s"}`}.{s.contribution.share!==null&&` About ${s.contribution.share}% of counted commits, ${s.contribution.people} contributor${s.contribution.people===1?"":"s"}.`}</p>
        <ul className="list-disc pl-5">{s.contribution.notes.map(n=><li key={n}>{n}</li>)}</ul><p className={muted}>Commit counts do not measure skill or quality.</p></div>
      <div className="space-y-2"><h3 className="font-semibold">What the code shows</h3>{Object.entries(s.capabilities).sort((x,y)=>y[1].level-x[1].level).map(([key,c])=>{const rows=data.evidence.filter(e=>e.capability===key);return <details key={key} className={inset}><summary className="cursor-pointer"><strong>{c.label}</strong> <Badge tone={c.level>=5?"Strong":c.level===4?"Developing":""}>{levels[c.level]}</Badge></summary>
        <ul className="mt-2 space-y-2">{rows.slice(0,8).map(e=><li key={e.id}><a className="underline" href={source(data.repository,data.commit,e.path,e.start)} target="_blank" rel="noreferrer">{e.path}{lines(e)}</a>{e.symbol&&` · ${e.symbol}`}<br/>{e.note}<br/><span className={muted}>{levels[e.level]} · {people[e.attribution]}{e.attribution==="candidate"&&` (${e.commit.slice(0,10)})`}</span></li>)}</ul>{rows.length>8&&<p className={muted}>and {rows.length-8} more</p>}</details>})}</div>
      <div><h3 className="font-semibold">Tests and structure</h3><p>{s.tests} tests in {s.test_files.length} file{s.test_files.length===1?"":"s"}. {s.tested_files} source files are imported by tests. Tests were not run. {s.functions} functions, {s.documented} documented.</p>{s.hardest[0]&&<p>Most complex: {s.hardest[0].name} in {s.hardest[0].path} (complexity {s.hardest[0].value}).</p>}</div>
      {s.issues.length>0&&<div><h3 className="font-semibold">Points to check</h3><ul className="list-disc pl-5">{s.issues.slice(0,10).map((i,n)=><li key={n}>{i.note} ({i.path}, line {i.line})</li>)}</ul></div>}
      {s.unused.length>0&&<p>Declared but not seen imported: {s.unused.join(", ")}.</p>}
      <p className={muted}>Static analysis reads code as text. It cannot show that the project runs or is correct.</p></>}
  </div>;
}
