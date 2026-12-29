import {useState} from "react";
import {useSearchParams} from "react-router-dom";
import {EmptyState,PageHeader,Panel,PanelHeader,Tabs} from "../../../components/system";
import {button} from "../../../components/system/styles";
import {api} from "../../../lib/api";
import {ApplyDialog} from "../resume/ApplyDialog";
import {Compare} from "./Compare";
import {Details} from "./Details";
import {Listings} from "./Listings";
import {Preferences} from "./Preferences";
import {Saved} from "./Saved";
import {Search} from "./Search";
import {ActionState,Cards,LoadState,Pages,Rows,day,get,muted,panel,useAction,useFresh,type Actions,type Feed,type Job} from "./shared";

const views=[["feed","For you"],["search","Search"],["all","All listings"],["saved","Saved"],["compare","Compare"],["alerts","Alerts"],["preferences","Preferences"]] as const;
/** The backend is older than this page, or its database update is still pending. */
const pending=(e:unknown)=>[404,503].includes((e as {status?:number}).status??0);

export function Board({internships=false}:{internships?:boolean}) {
  const [params,setParams]=useSearchParams();
  const [version,setVersion]=useState(0),[picked,setPicked]=useState<number[]>([]),[choosing,setChoosing]=useState<{id:number;title:string}>();
  const feed=useFresh<Feed|"pending">(()=>get<Feed>("/feed").catch(e=>{if(pending(e)) return "pending" as const;throw e}),"feed",version);
  const action=useAction();
  const change=(next:Record<string,string|undefined>)=>setParams(p=>{const n=new URLSearchParams(p);for(const [k,v] of Object.entries(next)) if(v===undefined) n.delete(k);else n.set(k,v);return n});
  const off=feed.data==="pending",view=off?"all":params.get("view")??"feed",job=Number(params.get("job"))||0;
  const refresh=()=>setVersion(v=>v+1);
  const actions:Actions={open:id=>change({job:String(id)}),apply:setChoosing,busy:!!action.busy,picked,pick:id=>setPicked(p=>p.includes(id)?p.filter(x=>x!==id):[...p,id].slice(0,4)),
    act:(label,work)=>void action.run(label,async()=>{await work();refresh()})};
  const apply=async(id:number,resume?:number)=>{await action.run("Applying",async()=>{await api.post("/applications",{job_id:id,...(resume?{resume_version_id:resume}:{})});refresh();return "Application submitted!"})};
  return <div className="max-w-5xl space-y-6 text-ink [overflow-wrap:anywhere]">
    <PageHeader title={internships?"Explore Internships":"Find Your Next Job"} text={internships?"Internships ordered by how well they fit your skills and preferences.":"Open jobs and internships, ordered by how well they fit your skills and preferences."}/>
    {off?<p role="status" className={panel}>Personal recommendations, search and saved jobs will be available after the pending update. You can browse and apply below.</p>:
      <Tabs label="Job sections" items={views.map(([id,name])=>[id,id==="compare"&&picked.length>0?`${name} (${picked.length})`:name] as const)} active={view} go={id=>change({view:id,section:undefined,page:undefined})}/>}
    <ActionState {...action}/>
    {view==="all"?<Listings internships={internships} apply={setChoosing} version={version}/>:view==="search"?<Search internships={internships} actions={actions} version={version}/>:view==="saved"?<Saved actions={actions} version={version}/>:view==="compare"?<Compare actions={actions}/>:
      view==="alerts"?<Alerts version={version} open={actions.open} settings={()=>change({view:"preferences"})}/>:view==="preferences"?<Preferences changed={refresh}/>:
      params.get("section")||internships?<One name={params.get("section")??"internships"} page={Number(params.get("page"))||1} actions={actions} version={version} go={p=>change({page:String(p)})} back={internships?undefined:()=>change({section:undefined,page:undefined})} feed={feed.data as Feed|undefined} link={l=>change({view:l})}/>:
      feed.data?<Home feed={feed.data as Feed} actions={actions} more={k=>change({section:k,page:undefined})} link={l=>change({view:l})}/>:<LoadState error={feed.error} loading={!feed.error&&"Loading your recommendations…"} retry={feed.reload}/>}
    {!off&&job>0&&!choosing&&<Details key={job} id={job} actions={actions} version={version} close={()=>change({job:undefined})}/>}
    {choosing&&<ApplyDialog key={choosing.id} job={choosing} close={()=>setChoosing(undefined)} apply={v=>apply(choosing.id,v)}/>}
  </div>;
}

function Tips({feed,link}:{feed?:Feed;link:(l:string)=>void}) {
  if(!feed?.tips.length) return null;
  return <section className={panel+" space-y-2"}><h2 className="font-semibold">{feed.cold?"RecruitO does not know you yet":"Make these recommendations better"}</h2>{feed.cold&&<p className="text-sm">These jobs are ordered by date and your stated preferences only.</p>}
    <ul className="list-disc space-y-1 pl-5 text-sm">{feed.tips.map(t=><li key={t.text}>{t.text} {t.link.startsWith("/")?<a className="underline" href={t.link}>Open</a>:<button type="button" className="underline" onClick={()=>link(t.link)}>Open preferences</button>}</li>)}</ul></section>;
}

function Home({feed,actions,more,link}:{feed:Feed;actions:Actions;more:(k:string)=>void;link:(l:string)=>void}) {
  const some=feed.sections.filter(s=>s.total>0),listed=some.filter(s=>s.jobs.length),repeated=some.filter(s=>!s.jobs.length);
  const all=(s:Feed["sections"][number])=><button type="button" className={button.text+" shrink-0"} aria-label={"See all: "+s.title} onClick={()=>more(s.key)}>See all {s.total}</button>;
  return <div className="space-y-6"><Tips feed={feed} link={link}/>{!some.length&&<EmptyState title="There is no open job for you right now"><p>Jobs you applied to or hid are not shown here.</p></EmptyState>}
    {listed.map((s,i)=><Panel key={s.key} aria-label={s.title}><div className="flex items-start justify-between gap-4 px-5 pb-4 pt-4"><div><h2 className="text-[17px] font-semibold tracking-[-0.01em]">{s.title}</h2><p className="mt-0.5 text-sm text-soft">{s.why}</p></div>{s.total>s.jobs.length&&all(s)}</div>
      <Rows jobs={s.jobs} actions={actions} lead={i===0}/></Panel>)}
    {repeated.length>0&&<Panel aria-labelledby="more-ways"><PanelHeader id="more-ways" title="More ways to browse"/><p className="px-5 text-sm text-soft">The jobs in these groups are already shown above.</p><ul className="mt-2 divide-y divide-line">{repeated.map(s=><li key={s.key} className="flex items-center justify-between gap-4 px-5 py-3 text-sm"><div><p className="font-medium">{s.title}</p><p className="text-soft">{s.why}</p></div>{all(s)}</li>)}</ul></Panel>}
    <details className="text-sm"><summary className="rc-focus w-fit cursor-pointer rounded font-medium text-brand-ink">How the order is decided</summary><p className="mt-2 max-w-[72ch] text-soft">{feed.notice}</p><ul className="mt-2 list-disc pl-5 text-soft">{feed.weights.map(w=><li key={w.key}>{w.label}: {Math.round(100*w.weight)}%</li>)}</ul><p className="mt-2 max-w-[72ch] text-soft">Unknown parts count below average. A stated rule you do not meet lowers the fit. Updated {day(feed.computed)}.</p></details></div>;
}

function One({name,page,actions,version,go,back,feed,link}:{name:string;page:number;actions:Actions;version:number;go:(p:number)=>void;back?:()=>void;feed?:Feed;link:(l:string)=>void}) {
  const {data,error,reload}=useFresh(()=>get<{title:string;why:string;total:number;size:number;jobs:Job[]}>(`/sections/${name}?page=${page}`),`${name}:${page}`,version);
  return <div className="space-y-4">{back?<button type="button" className={button.secondary} onClick={back}>Back to all sections</button>:<Tips feed={feed} link={link}/>}{!data&&<LoadState error={error} loading={!error&&"Loading…"} retry={reload}/>}
    {data&&<><div><h2 className="text-[17px] font-semibold tracking-[-0.01em]">{data.title} ({data.total})</h2><p className="mt-0.5 text-sm text-soft">{data.why}</p></div>{data.jobs.length?<Cards jobs={data.jobs} actions={actions} lead/>:<p className={panel}>{name==="internships"?"There is no open internship for you right now. Full-time jobs are never listed here.":"No job belongs here right now."}</p>}<Pages page={page} size={data.size} total={data.total} go={go}/></>}</div>;
}

function Alerts({version,open,settings}:{version:number;open:(id:number)=>void;settings:()=>void}) {
  const {data,error,reload}=useFresh(()=>get<{on:boolean;kinds:Record<string,string>;items:{id:number;kind:string;reason:string;created:string;job:Job}[]}>("/alerts"),"alerts",version);
  if(!data) return <LoadState error={error} loading={!error&&"Loading your alerts…"} retry={reload}/>;
  return <Panel aria-label="Job alerts"><div className="flex flex-wrap items-center justify-between gap-2 px-5 py-4"><h2 className="text-[17px] font-semibold tracking-[-0.01em]">Job alerts are {data.on?"on":"off"}</h2><button type="button" className={button.secondary} onClick={settings}>Change alerts</button></div>
    {!data.items.length&&<p className={muted+" px-5 pb-5"}>{data.on?"Nothing new yet. New alerts also appear under the bell.":"Turn alerts on to hear about new matches and deadlines."}</p>}
    <ul className="divide-y divide-line">{data.items.map(a=><li key={a.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5 text-sm first:border-t first:border-line"><div><p className="font-medium">{a.reason}</p><p className={muted}>{data.kinds[a.kind]} · {day(a.created)}{a.job.state!=="open"&&" · no longer open"}</p></div><button type="button" className={button.secondary} aria-label={"Open "+a.job.title} onClick={()=>open(a.job.id)}>Open</button></li>)}</ul></Panel>;
}
