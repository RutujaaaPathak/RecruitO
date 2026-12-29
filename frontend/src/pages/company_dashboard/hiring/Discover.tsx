import {useState,type FormEvent,type ReactNode} from "react";
import {ActionState,Badge,Button,Check,Confirm,Empty,JobPick,LoadState,Page,Pager,Pick,State,Tabs,Text,day,del,hget,inset,muted,nice,panel,plural,post,primary,put,useAccess,useAction,useJobList,useLoad,useView,when,words,type JobRef,type Named} from "./shared";
import {BackButton} from "../../../components/system";
import {button} from "../../../components/system/styles";
import type {Pool} from "./Pools";

export type Filters={role:string|null;about:string|null;required:string[];preferred:string[];modes:string[];locations:string[];employment:string[];experience:number|null;graduation_from:number|null;graduation_to:number|null;available:string|null;notice:number|null;budget:number|null;domains:string[];proven:boolean};
type Evidence={source:string;label:string;text:string};
export type Requirement={text:string;kind:string;importance:string;state:string;label:string;reason:string;evidence:Evidence[]};
type Match={score:number;requirements:Requirement[];preferences:Record<string,number|null>};
export type Card={id:number;name:string;headline:string;summary:string;roles:string[];technologies:string[];locations:string[];modes:string[];employment:string[];pay:string|null;available:string|null;notice_days:number|null;graduation:number|null;years:number|null;relocate:boolean|null;invites:boolean;
  shared:{resume:boolean;projects:string[];skills:string[]};updated:string;match?:Match;reasons?:string[];unstated?:string[]};
type Found={filters:Filters;reading:{key:string;value?:string;text:string}[];notes:{kind:string;text:string}[];semantic:boolean;total:number;page:number;size:number;candidates:Card[];job:JobRef|null};
type Section={title:string;kind:string;items:{title:string;subtitle:string;start:string;end:string;text:string;bullets:string[];tags:string[]}[]};
export type FullProfile=Card&{evidence:{skill:string;reason:string}[];sections:Section[];withheld:string[]};
type Detail={profile:FullProfile;match:Match;reasons:string[];unstated:string[];questions:{topic:string;question:string;look_for:string;importance:string}[];unresolved:{text:string;state:string;label:string;reason:string}[];note:string;contact:{email:string;phone:string|null}|null;pools:(Named&{saved:boolean})[]};
type Answer={answer:string;sources:{number:number;source:string;label:string;text:string;observed:string|null}[];abstained:boolean};
type Search={id:number;name:string;query:string;filters:Filters;reading:{text:string}[];job:number|null;alert:boolean;by:string;created:string;found:number};
export type Invitation={id:number;status:string;message:string;created:string;expires:string;viewed:boolean;responded:string|null;application:number|null;contact_shared:boolean;job:JobRef&{location:string|null;type:string|null;open:boolean};thread:{id:number;mine:boolean;body:string;at:string}[];
  candidate:Named&{available:boolean};contact:{email:string;phone:string|null}|null;sender:string|null;company:Named};

const views=[["search","Search"],["recommended","Recommended"],["searches","Saved searches"],["invitations","Invitations"],["recent","Recently viewed"]] as const;
const keys=views.map(v=>v[0]);

export default function Discover() {
  const {view,params,go}=useView(keys);
  const candidate=Number(params.get("candidate"))||0,job=Number(params.get("job"))||0,chosen=(params.get("compare")??"").split(",").map(Number).filter(Boolean);
  const [picked,setPicked]=useState<Card[]>([]);
  const toggle=(c:Card)=>setPicked(p=>p.some(x=>x.id===c.id)?p.filter(x=>x.id!==c.id):p.length<4?[...p,c]:p);
  const open=(id:number,j?:number|null)=>go({candidate:id,job:j??null,compare:null});
  return <Page title="Discover Talent" need={["discover"]} note="Only candidates who chose to be found by your company appear here.">
    {candidate?<Profile id={candidate} job={job} back={()=>go({candidate:null})} setJob={j=>go({job:j||null})}/>:chosen.length>1&&job?<Compare ids={chosen} job={job} back={()=>go({compare:null})} open={id=>open(id,job)}/>:<>
      <Tabs items={views} view={view} go={v=>go({view:v,search:null,id:null})}/>
      {picked.length>0&&<CompareBar picked={picked} clear={()=>setPicked([])} job={job} go={j=>go({compare:picked.map(p=>p.id).join(","),job:j})}/>}
      {view==="search"&&<SearchView key={params.get("search")??""} saved={Number(params.get("search"))||0} startJob={job} open={open} picked={picked.map(p=>p.id)} toggle={toggle}/>}
      {view==="recommended"&&<Recommended open={open}/>}
      {view==="searches"&&<Searches run={id=>go({view:"search",search:id})}/>}
      {view==="invitations"&&<Invitations open={open}/>}
      {view==="recent"&&<Recent open={open}/>}</>}
  </Page>;
}

function CompareBar({picked,clear,job,go}:{picked:Card[];clear:()=>void;job:number;go:(job:number)=>void}) {
  const jobs=useJobList(),[j,setJ]=useState<number|"">(job||"");
  return <section aria-label="Comparison" className={inset+" flex flex-wrap items-end gap-3"}><p className="text-sm">Compare {picked.map(p=>p.name).join(", ")}</p><JobPick jobs={jobs.data} value={j} change={setJ} label="For vacancy"/>
    <Button className={primary} disabled={picked.length<2||!j} onClick={()=>go(Number(j))}>Compare {picked.length} of up to 4</Button><Button variant="outline" onClick={clear}>Clear</Button></section>;
}

const list=(v:string[])=>v.join(", ");
const year=(v:string)=>v?Number(v):null;
export function FilterForm({value,run,busy}:{value:Filters;run:(f:Filters)=>void;busy:boolean}) {
  const s=(n:number|string|null)=>n===null?"":String(n);
  const [v,setV]=useState({role:value.role??"",about:value.about??"",required:list(value.required),preferred:list(value.preferred),locations:list(value.locations),experience:s(value.experience),from:s(value.graduation_from),to:s(value.graduation_to),notice:s(value.notice),budget:s(value.budget),available:value.available??""});
  const [modes,setModes]=useState(value.modes),[kinds,setKinds]=useState(value.employment),[proven,setProven]=useState(value.proven),[domains,setDomains]=useState(value.domains);
  const set=(k:keyof typeof v)=>(x:string)=>setV({...v,[k]:x});
  const box=(label:string,all:Record<string,string>,on:string[],change:(v:string[])=>void)=><fieldset><legend className="text-sm font-medium">{label}</legend><div className="mt-1 flex flex-wrap gap-3">{Object.entries(all).map(([k,t])=><Check key={k} label={t} value={on.includes(k)} change={c=>change(c?[...on,k]:on.filter(x=>x!==k))}/>)}</div></fieldset>;
  return <form className="space-y-3" onSubmit={e=>{e.preventDefault();run({role:v.role.trim()||null,about:v.about.trim()||null,required:words(v.required),preferred:words(v.preferred),locations:words(v.locations),modes,employment:kinds,domains,proven,experience:year(v.experience),graduation_from:year(v.from),graduation_to:year(v.to),notice:year(v.notice),budget:year(v.budget),available:v.available||null})}}>
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4"><Text label="Role" value={v.role} change={set("role")}/><Text label="Required skills" value={v.required} change={set("required")}/><Text label="Preferred skills" value={v.preferred} change={set("preferred")}/><Text label="Locations" value={v.locations} change={set("locations")}/>
      <Text label="Minimum years of experience" type="number" min={0} max={50} step={.5} value={v.experience} change={set("experience")}/><Text label="Notice period up to (days)" type="number" min={0} max={365} value={v.notice} change={set("notice")}/><Text label="Available by" type="date" value={v.available} change={set("available")}/><Text label="Pay up to (₹ per month)" type="number" min={0} value={v.budget} change={set("budget")}/>
      <Text label="Graduated from year" type="number" min={1980} max={2100} value={v.from} change={set("from")}/><Text label="Graduated to year" type="number" min={1980} max={2100} value={v.to} change={set("to")}/></div>
    <Text label="Work they have done, in your own words" value={v.about} change={set("about")} maxLength={300}/>
    <div className="flex flex-wrap gap-6">{box("Work mode",{remote:"Remote",hybrid:"Hybrid",onsite:"On-site"},modes,setModes)}{box("Employment",{full_time:"Full-time",part_time:"Part-time",internship:"Internship",contract:"Contract"},kinds,setKinds)}</div>
    {domains.length>0&&<p className="flex flex-wrap items-center gap-2 text-sm">Project areas: {domains.map(d=><Button key={d} type="button" size="sm" variant="outline" onClick={()=>setDomains(domains.filter(x=>x!==d))}>{nice(d)} ×</Button>)}</p>}
    <Check label="Required skills must be shown in shared work, not only listed" value={proven} change={setProven}/>
    <Button className={primary} disabled={busy}>Search with these filters</Button></form>;
}

function SearchView({saved,startJob,open,picked,toggle}:{saved:number;startJob:number;open:(id:number,job?:number|null)=>void;picked:number[];toggle:(c:Card)=>void}) {
  const jobs=useJobList(),{can}=useAccess();
  const [query,setQuery]=useState(""),[job,setJob]=useState<number|"">(startJob||""),[sort,setSort]=useState("match"),[found,setFound]=useState<Found>(),[count,setCount]=useState(0),[name,setName]=useState(""),[alert,setAlert]=useState(true);
  const a=useAction();
  const run=(filters:Filters|null,page=1,order=sort)=>a.act(async()=>{setFound(await post("/talent/search",{query,filters,job:job||null,sort:order,page}) as unknown as Found);setCount(n=>n+1)});
  const start=useLoad(async()=>{if(!saved) return null;const s=(await hget<Search[]>("/searches")).find(x=>x.id===saved);if(s){setQuery(s.query);setJob(s.job??"");setFound(await post("/talent/search",{filters:s.filters,job:s.job}) as unknown as Found);setCount(n=>n+1)}return null},"saved"+saved);
  return <div className="space-y-4">
    <form className={panel+" space-y-3"} onSubmit={(e:FormEvent)=>{e.preventDefault();void run(null)}}>
      <Text label="Describe who you are looking for" value={query} change={setQuery} maxLength={400} placeholder="Python developer in Pune with FastAPI, Docker preferred, available in 30 days"/>
      <div className="flex flex-wrap items-end gap-3"><JobPick jobs={jobs.data} value={job} change={setJob} none="No vacancy" label="Match a vacancy (optional)"/><Button className={primary} disabled={a.busy||!query.trim()&&!job}>{a.busy?"Searching…":"Search"}</Button></div>
      <p className={muted}>Search by role, skills, location and availability. Personal characteristics are not used.</p></form>
    <ActionState {...a}/><LoadState error={start.error} loading={false} retry={()=>void start.reload()}/>
    {found&&<><section className={panel+" space-y-3"} aria-label="How the search was read"><h2 className="font-semibold text-[15px] tracking-[-0.01em]">How your search was read</h2>
        {found.notes.map((n,i)=><p key={i} className={"text-sm "+(n.kind==="rejected"?"rounded-lg bg-warn-tint p-3 text-warn":"")}>{n.text}</p>)}
        <p className="flex flex-wrap gap-2">{found.reading.length?found.reading.map((r,i)=><Badge key={i}>{r.text}</Badge>):<span className={muted}>No filter was recognised. Everyone who shares a profile with you is listed.</span>}</p>
        <details open={!found.reading.length}><summary className="cursor-pointer text-sm font-medium">Edit filters</summary><div className="mt-3"><FilterForm key={count} value={found.filters} busy={a.busy} run={f=>void run(f)}/></div></details>
        <form className="flex flex-wrap items-end gap-3" onSubmit={e=>{e.preventDefault();void a.act(async()=>{await post("/searches",{name,query,filters:found.filters,job:job||null,alert});setName("");return "Search saved."})}}><Text label="Save as" value={name} change={setName} maxLength={60}/><Check label="Tell me about new matches" value={alert} change={setAlert}/><Button variant="outline" disabled={!name.trim()||a.busy}>Save search</Button></form></section>
      <div className="flex flex-wrap items-end justify-between gap-3"><p role="status">{plural(found.total,"candidate")}{found.job&&` for ${found.job.title}`}. {!found.semantic&&"Meaning search is not available now, so words and skills were used."}</p>
        <Pick label="Order" value={sort} change={v=>{setSort(v);void run(found.filters,1,v)}}><option value="match">Match</option><option value="recent">Recently updated</option><option value="experience">Experience</option></Pick></div>
      {found.candidates.length?<ul className="space-y-3">{found.candidates.map(c=><li key={c.id}><CandidateCard c={c} open={()=>open(c.id,found.job?.id)} extra={<><Check label="Compare" value={picked.includes(c.id)} change={()=>toggle(c)} disabled={picked.length>=4&&!picked.includes(c.id)}/>{can("pools")&&<SaveButton id={c.id}/>}</>}/></li>)}</ul>:<Empty>No candidate who shares a profile with you fits. Remove a filter, or make a skill preferred instead of required.</Empty>}
      <Pager page={found.page} size={found.size} total={found.total} go={p=>void run(found.filters,p)}/></>}
  </div>;
}

function SaveButton({id}:{id:number}) {
  const a=useAction(),[on,setOn]=useState(false);
  return <><Button size="sm" variant="outline" disabled={a.busy} onClick={()=>void a.act(async()=>{if(on) await del(`/saved/${id}`);else await put(`/saved/${id}`);setOn(!on)})}>{on?"Saved":"Save"}</Button>{a.error&&<span role="alert" className="text-sm">{a.error}</span>}</>;
}

export function CandidateCard({c,open,extra,children}:{c:Card;open:()=>void;extra?:ReactNode;children?:ReactNode}) {
  const facts=[c.years!==null&&`${c.years} years stated`,c.locations.join(", "),c.modes.join(", "),c.employment.join(", "),c.available&&`Available ${day(c.available)}`,c.notice_days!==null&&`${c.notice_days} days notice`].filter(Boolean);
  // Skills without any information are named once in the reasons, so only what is known gets a label here.
  const skills=(c.match?.requirements??[]).filter(r=>r.kind==="skill"&&r.state!=="not_shared"),known=[...new Set(skills.map(r=>r.label))].map(l=>[l,skills.filter(r=>r.label===l)] as const);
  return <article className={panel+" space-y-2"} aria-label={c.name}><div className="flex flex-wrap items-start justify-between gap-3"><div className="min-w-0"><h3 className="font-semibold">{c.name}</h3>{c.headline&&<p className="break-words text-sm">{c.headline}</p>}<p className={muted}>{facts.join(" · ")||"No preferences shared"}</p></div>
      <div className="flex flex-wrap items-center gap-3">{extra}<button type="button" className={button.secondary} onClick={open}>View profile</button></div></div>
    {c.reasons&&c.reasons.length>0&&<p className="max-w-[80ch] text-sm">{c.reasons.join(" ")}</p>}
    {known.map(([label,rows])=><p key={label} className="flex flex-wrap items-center gap-1.5 text-sm"><span className={muted}>{label}</span>{rows.map(r=><State key={r.text} state={r.state} label={r.text}/>)}</p>)}
    {c.unstated&&c.unstated.length>0&&<p className={muted}>Not stated: {c.unstated.join(", ")}</p>}{children}</article>;
}

function Recommended({open}:{open:(id:number,job?:number)=>void}) {
  const {data,error,busy,reload}=useLoad(()=>hget<{job:JobRef;total:number;candidates:Card[]}[]>("/talent/recommended"),"recommended");
  if(!data) return <LoadState error={error} loading={busy&&"Comparing shared profiles with your open vacancies"} retry={()=>void reload()}/>;
  if(!data.length) return <Empty>Post an open vacancy to see candidates who fit it.</Empty>;
  return <>{data.map(g=><section key={g.job.id} className="space-y-3"><h2 className="text-[17px] font-semibold tracking-[-0.01em]">{g.job.title} <span className={muted+" font-normal tracking-normal"}>{plural(g.total,"candidate")}</span></h2>{g.candidates.length?g.candidates.map(c=><CandidateCard key={c.id} c={c} open={()=>open(c.id,g.job.id)}/>):<Empty>No shared profile fits this vacancy yet.</Empty>}</section>)}</>;
}
function Recent({open}:{open:(id:number)=>void}) {
  const {data,error,busy,reload}=useLoad(()=>hget<(Card&{viewed:string})[]>("/talent/recent"),"recent");
  if(!data) return <LoadState error={error} loading={busy&&"Loading"} retry={()=>void reload()}/>;
  return data.length?<div className="space-y-3">{data.map(c=><CandidateCard key={c.id} c={c} open={()=>open(c.id)}><p className={muted}>You viewed this on {when(c.viewed)}</p></CandidateCard>)}</div>:<Empty>You have not opened a profile yet.</Empty>;
}
function Searches({run}:{run:(id:number)=>void}) {
  const {data,error,busy,reload}=useLoad(()=>hget<Search[]>("/searches"),"searches"),a=useAction();
  if(!data) return <LoadState error={error} loading={busy&&"Loading"} retry={()=>void reload()}/>;
  return <><ActionState {...a}/>{data.length?data.map(s=><article key={s.id} className={panel+" space-y-2"}><h3 className="font-semibold">{s.name}</h3>{s.query&&<p className="text-sm">“{s.query}”</p>}<p className="flex flex-wrap gap-2">{s.reading.map((r,i)=><Badge key={i}>{r.text}</Badge>)}</p>
    <p className={muted}>Saved by {s.by} on {day(s.created)}. {s.alert?"New matches are announced.":"No announcements."}</p>
    <div className="flex flex-wrap gap-2"><Button size="sm" className={primary} onClick={()=>run(s.id)}>Open</Button><Button size="sm" variant="outline" disabled={a.busy} onClick={()=>void a.act(async()=>{await put(`/searches/${s.id}/alert`,{on:!s.alert});await reload()})}>{s.alert?"Stop announcements":"Announce new matches"}</Button>
      <Confirm ask="Delete this search?" destructive disabled={a.busy} run={()=>void a.act(async()=>{await del(`/searches/${s.id}`);await reload()})}>Delete</Confirm></div></article>):<Empty>Save a search to run it again and hear about new matches.</Empty>}</>;
}

export function Requirements({rows}:{rows:Requirement[]}) {
  return <ul className="space-y-2">{rows.map((r,i)=><li key={i} className={inset+" !p-3 text-sm"}><p className="flex flex-wrap items-center gap-2"><span className="font-medium">{r.text}</span><State state={r.state} label={r.label}/>{r.importance==="preferred"&&<span className={muted}>preferred</span>}</p><p>{r.reason}</p>
    {r.evidence.length>0&&<details><summary className="cursor-pointer">Evidence ({r.evidence.length})</summary><ul className="mt-1 space-y-1">{r.evidence.map((e,j)=><li key={j}><b>{e.source}{e.label&&`: ${e.label}`}</b><br/>{e.text}</li>)}</ul></details>}</li>)}</ul>;
}
export function ProfileView({p}:{p:FullProfile}) {
  const facts:[string,string|null|false][]=[["Looking for",p.roles.join(", ")],["Technologies named",p.technologies.join(", ")],["Locations",p.locations.join(", ")],["Work mode",p.modes.join(", ")],["Employment",p.employment.join(", ")],["Expected pay",p.pay],["Available from",p.available&&day(p.available)],["Notice period",p.notice_days!==null&&`${p.notice_days} days`],["Graduation",p.graduation!==null&&String(p.graduation)],["Experience stated",p.years!==null&&`${p.years} years`],["Relocation",p.relocate===null?null:p.relocate?"Possible":"Not wanted"]];
  return <div className="space-y-4">{p.headline&&<p className="font-medium">{p.headline}</p>}{p.summary&&<p className="whitespace-pre-wrap text-sm">{p.summary}</p>}
    <dl className="grid gap-2 text-sm sm:grid-cols-2 lg:grid-cols-3">{facts.map(([k,v])=><div key={k}><dt className={muted}>{k}</dt><dd>{v||"Not shared"}</dd></div>)}</dl>
    {p.evidence.length>0&&<div><h3 className="font-semibold">Skill evidence</h3><ul className="list-disc pl-5 text-sm">{p.evidence.map(e=><li key={e.skill}><b>{e.skill}</b>: {e.reason}</li>)}</ul></div>}
    {p.sections.length?p.sections.map((s,i)=><details key={i} open={s.kind==="projects"||s.kind==="experience"}><summary className="cursor-pointer font-semibold">{s.title}</summary><div className="mt-2 space-y-3 text-sm">{s.items.map((x,j)=><div key={j}><p className="font-medium">{[x.title,x.subtitle,[x.start,x.end].filter(Boolean).join(" to ")].filter(Boolean).join(" · ")}</p>{x.text&&<p className="whitespace-pre-wrap">{x.text}</p>}<ul className="list-disc pl-5">{x.bullets.map((b,k)=><li key={k}>{b}</li>)}</ul>{x.tags.length>0&&<p className={muted}>{x.tags.join(", ")}</p>}</div>)}</div></details>):<p className={muted}>No resume or project is shared.</p>}
    {p.withheld.map(w=><p key={w} className={muted}>{w}</p>)}</div>;
}

function Profile({id,job,back,setJob}:{id:number;job:number;back:()=>void;setJob:(j:number|"")=>void}) {
  const {data,error,busy,reload}=useLoad(()=>hget<Detail>(`/talent/${id}${job?`?job=${job}`:""}`),`p${id}-${job}`),jobs=useJobList(),{can}=useAccess();
  return <div className="space-y-4"><BackButton onClick={back}>Back</BackButton>
    <LoadState error={error} loading={!data&&busy&&"Loading profile"} retry={()=>void reload()}/>
    {data&&<div className="grid gap-4 lg:grid-cols-3"><div className="space-y-4 lg:col-span-2">
      <section className={panel+" space-y-3"}><h2 className="text-[17px] font-semibold tracking-[-0.01em]">{data.profile.name}</h2>{data.contact&&<p className="text-sm">Shared contact: <a className="font-medium text-brand-ink underline-offset-4 hover:underline" href={`mailto:${data.contact.email}`}>{data.contact.email}</a>{data.contact.phone&&` · ${data.contact.phone}`}</p>}<ProfileView p={data.profile}/></section>
      <section className={panel+" space-y-3"}><h2 className="font-semibold text-[15px] tracking-[-0.01em]">Match with a vacancy</h2><JobPick jobs={jobs.data} value={job||""} change={setJob}/>
        {job?<><ul className="list-disc pl-5 text-sm">{data.reasons.map(r=><li key={r}>{r}</li>)}</ul>{data.unstated.length>0&&<p className={muted}>Not stated: {data.unstated.join(", ")}</p>}<Requirements rows={data.match.requirements}/><p className={muted}>{data.note}</p></>:<p className={muted}>Choose a vacancy to compare its requirements with what this candidate shares.</p>}</section>
      {data.questions.length>0&&<section className={panel+" space-y-2"}><h2 className="font-semibold text-[15px] tracking-[-0.01em]">Questions to discuss</h2><ol className="list-decimal space-y-2 pl-5 text-sm">{data.questions.map(q=><li key={q.topic}><p>{q.question}</p><p className={muted}>Look for: {q.look_for}</p></li>)}</ol></section>}</div>
      <aside className="space-y-4"><AskBox id={id} job={job}/>{can("pools")&&<PoolBox id={id} held={data.pools} reload={reload}/>}{can("invite")&&<InviteBox id={id} job={job} takes={data.profile.invites}/>}</aside></div>}</div>;
}
function AskBox({id,job}:{id:number;job:number}) {
  const [q,setQ]=useState(""),[r,setR]=useState<Answer>(),a=useAction();
  return <section className={panel+" space-y-3"}><h2 className="font-semibold text-[15px] tracking-[-0.01em]">Ask about the shared material</h2><form className="space-y-2" onSubmit={e=>{e.preventDefault();void a.act(async()=>{setR(await post(`/talent/${id}/ask`,{question:q,job:job||null}) as unknown as Answer)})}}><Text label="Question" value={q} change={setQ} maxLength={400} placeholder="What have they built with FastAPI?"/><Button size="sm" className={primary} disabled={a.busy||q.trim().length<3}>Ask</Button></form><ActionState {...a}/>
    {r&&<div role="status" className="space-y-2 text-sm"><p className="whitespace-pre-wrap">{r.answer}</p>{r.sources.length>0&&<details><summary className="cursor-pointer font-medium">Sources ({r.sources.length})</summary><ol className="mt-2 space-y-2">{r.sources.map(s=><li key={s.number} className={inset+" !p-2"}>[{s.number}] {s.source}: {s.label}{s.observed&&` (${day(s.observed)})`}<br/>{s.text}</li>)}</ol></details>}</div>}</section>;
}
function PoolBox({id,held,reload}:{id:number;held:(Named&{saved:boolean})[];reload:()=>void}) {
  const pools=useLoad(()=>hget<Pool[]>("/pools"),"pools"),[p,setP]=useState(""),[note,setNote]=useState(""),[tags,setTags]=useState(""),a=useAction();
  return <section className={panel+" space-y-3"}><h2 className="font-semibold text-[15px] tracking-[-0.01em]">Talent pools</h2>{held.length>0&&<p className="flex flex-wrap gap-2">{held.map(h=><Badge key={h.id}>{h.name}</Badge>)}</p>}
    <form className="space-y-2" onSubmit={e=>{e.preventDefault();void a.act(async()=>{await put(`/pools/${p}/candidates/${id}`,{...(note.trim()&&{note}),...(tags.trim()&&{tags:words(tags)})});setNote("");setTags("");void reload();return "Saved to the pool."})}}><Pick label="Pool" value={p} change={setP}><option value="">Choose a pool</option>{pools.data?.map(x=><option key={x.id} value={x.id}>{x.name}</option>)}</Pick><Text label="Internal note" value={note} change={setNote} rows={2} maxLength={1000}/><Text label="Tags, separated by commas" value={tags} change={setTags}/><Button size="sm" className={primary} disabled={!p||a.busy}>Add to pool</Button></form><ActionState {...a}/></section>;
}
function InviteBox({id,job,takes}:{id:number;job:number;takes:boolean}) {
  const jobs=useJobList(),[j,setJ]=useState<number|"">(job||""),[text,setText]=useState(""),[days,setDays]=useState("14"),a=useAction();
  if(!takes) return <section className={panel}><h2 className="font-semibold text-[15px] tracking-[-0.01em]">Invite to apply</h2><p className={muted}>This candidate does not take invitations at the moment.</p></section>;
  return <section className={panel+" space-y-3"}><h2 className="font-semibold text-[15px] tracking-[-0.01em]">Invite to apply</h2><JobPick jobs={jobs.data} value={j} change={v=>{setJ(v);setText("")}} open/>
    <Button size="sm" variant="outline" disabled={!j||a.busy} onClick={()=>void a.act(async()=>{setText((await hget<{text:string}>(`/invitations/draft?candidate=${id}&job=${j}`)).text)})}>Write a draft</Button>
    <Text label="Message" value={text} change={setText} rows={8} maxLength={2000}/><Text label="Open for (days)" type="number" min={1} max={60} value={days} change={setDays}/>
    <Confirm ask="Send this invitation in RecruitO?" disabled={!j||text.trim().length<10||a.busy} run={()=>void a.act(async()=>{await post("/invitations",{candidate:id,job:j,message:text,days:Number(days)||14});setText("");return "Invitation sent. You will be told when the candidate answers."})}>Send invitation</Confirm><ActionState {...a}/><p className={muted}>The candidate is notified in RecruitO. No email is sent.</p></section>;
}

function Compare({ids,job,back,open}:{ids:number[];job:number;back:()=>void;open:(id:number)=>void}) {
  const {data,error,busy,reload}=useLoad(()=>post("/talent/compare",{candidates:ids,job}) as unknown as Promise<{job:JobRef;requirements:{text:string;importance:string}[];candidates:(Card&{requirements:Requirement[];preferences:Record<string,number|null>;unstated:string[]})[];note:string}>,`c${ids}-${job}`);
  const fit=(v:number|null|undefined)=>v===undefined?"Not part of this vacancy":v===null?"Not shared":v?"Fits":"Does not fit";
  return <div className="space-y-4"><BackButton onClick={back}>Back</BackButton><LoadState error={error} loading={!data&&busy&&"Comparing"} retry={()=>void reload()}/>
    {data&&<section className={panel+" space-y-3"}><h2 className="font-semibold text-[15px] tracking-[-0.01em]">For {data.job.title}</h2><p className={muted}>{data.note}</p><div className="overflow-x-auto"><table className="w-full min-w-[640px] text-left text-sm"><thead className="text-xs text-faint"><tr><th scope="col" className="px-2 py-2.5">Requirement</th>{data.candidates.map(c=><th key={c.id} scope="col" className="px-2 py-2.5"><button className="font-medium text-brand-ink underline-offset-4 hover:underline" onClick={()=>open(c.id)}>{c.name}</button></th>)}</tr></thead>
      <tbody>{data.requirements.map((r,i)=><tr key={i} className="border-t border-line align-top"><th scope="row" className="px-2 py-2.5 font-medium">{r.text}{r.importance==="preferred"&&<span className={muted}> (preferred)</span>}</th>{data.candidates.map(c=><td key={c.id} className="px-2 py-2.5"><State state={c.requirements[i].state} label={c.requirements[i].label}/><p className={muted}>{c.requirements[i].reason}</p></td>)}</tr>)}
        {[...new Set(data.candidates.flatMap(c=>Object.keys(c.preferences)))].map(k=><tr key={k} className="border-t border-line"><th scope="row" className="px-2 py-2.5 font-medium">{k}</th>{data.candidates.map(c=><td key={c.id} className="px-2 py-2.5">{fit(c.preferences[k])}</td>)}</tr>)}</tbody></table></div></section>}</div>;
}

function Invitations({open}:{open:(id:number,job?:number)=>void}) {
  const [status,setStatus]=useState(""),[page,setPage]=useState(1),{data,error,busy,reload}=useLoad(()=>hget<{total:number;page:number;size:number;quota:{limit:number;used:number;left:number};invitations:Invitation[]}>(`/invitations?page=${page}${status&&`&status=${status}`}`),`i${status}${page}`),a=useAction();
  return <div className="space-y-4"><div className="flex flex-wrap items-end justify-between gap-3"><Pick label="Status" value={status} change={v=>{setStatus(v);setPage(1)}}><option value="">All</option>{["pending","accepted","declined","expired","withdrawn"].map(s=><option key={s} value={s}>{nice(s)}</option>)}</Pick>{data&&<p className={muted}>{data.quota.left} of {data.quota.limit} invitations left for today</p>}</div>
    <LoadState error={error} loading={!data&&busy&&"Loading"} retry={()=>void reload()}/><ActionState {...a}/>
    {data&&!data.invitations.length&&<Empty>No invitations here. Open a profile to invite someone.</Empty>}
    {data?.invitations.map(i=><article key={i.id} className={panel+" space-y-2"}><div className="flex flex-wrap justify-between gap-2"><h3 className="font-semibold">{i.candidate.name} · {i.job.title}</h3><State state={i.status}/></div><p className={muted}>Sent by {i.sender} on {day(i.created)}, open until {day(i.expires)}. {i.viewed?"Seen.":"Not seen yet."} {i.application?"The candidate applied.":""}</p>
      {i.contact&&<p className="text-sm">Shared contact: {i.contact.email}{i.contact.phone&&` · ${i.contact.phone}`}</p>}<Thread other={i.candidate.name} i={i} act={async body=>{await post(`/invitations/${i.id}/messages`,{body});await reload()}}/>
      <div className="flex flex-wrap gap-2">{i.candidate.available&&<Button size="sm" variant="outline" onClick={()=>open(i.candidate.id,i.job.id)}>View profile</Button>}{i.status==="pending"&&<Confirm ask="Withdraw this invitation?" disabled={a.busy} run={()=>void a.act(async()=>{await post(`/invitations/${i.id}/withdraw`);await reload()})}>Withdraw</Confirm>}</div></article>)}
    {data&&<Pager {...data} go={setPage}/>}</div>;
}
export function Thread({i,act,other="Other side"}:{i:Pick2;act:(body:string)=>Promise<void>;other?:string}) {
  const [text,setText]=useState(""),a=useAction(),live=i.status==="pending"||i.status==="accepted";
  return <details open={i.thread.length>0}><summary className="cursor-pointer text-sm font-medium">Messages ({i.thread.length})</summary><div className="mt-2 space-y-2"><p className={inset+" whitespace-pre-wrap !p-3 text-sm"}>{i.message}</p>{i.thread.map(t=><p key={t.id} className={inset+" whitespace-pre-wrap !p-3 text-sm "+(t.mine?"ml-6":"mr-6")}><b>{t.mine?"You":other}</b> · {when(t.at)}<br/>{t.body}</p>)}
    {live&&<form className="flex flex-wrap items-end gap-2" onSubmit={e=>{e.preventDefault();void a.act(async()=>{await act(text);setText("")})}}><div className="min-w-0 flex-1"><Text label="Reply" value={text} change={setText} maxLength={1000}/></div><Button size="sm" variant="outline" disabled={!text.trim()||a.busy}>Send</Button></form>}<ActionState {...a}/></div></details>;
}
type Pick2=globalThis.Pick<Invitation,"message"|"thread"|"status">;
