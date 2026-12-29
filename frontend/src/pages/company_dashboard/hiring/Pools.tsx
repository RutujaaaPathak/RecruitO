import {useState} from "react";
import {BackButton} from "../../../components/system";
import {button,panel as frame} from "../../../components/system/styles";
import {useNavigate} from "react-router-dom";
import {ActionState,Badge,Button,Confirm,Empty,JobPick,LoadState,Page,Pager,Pick,Text,del,hget,inset,muted,panel,plural,post,primary,put,useAction,useJobList,useLoad,useView,when,words,type JobRef} from "./shared";
import {CandidateCard,type Card} from "./Discover";

export type Pool={id:number;name:string;note:string;saved:boolean;job:JobRef|null;people:number;by:string|null;created:string};
type Detail=Pool&{tags:string[];total:number;page:number;size:number;candidates:(Card&{note:string;tags:string[];added:string;by:string})[];unavailable:number;history:{action:string;by:string|null;at:string}[]};

export default function Pools() {
  const {params,go}=useView(["all"] as const),id=Number(params.get("pool"))||0;
  return <Page title="Talent Pools" need={["pools"]} note="Shared lists for your team. Someone who stops sharing their profile disappears from them at once.">{id?<PoolDetail key={id} id={id} back={()=>go({pool:null})}/>:<All open={p=>go({pool:p})}/>}</Page>;
}
function PoolForm({pool,done}:{pool?:Pool;done:()=>void}) {
  const jobs=useJobList(),[name,setName]=useState(pool?.name??""),[note,setNote]=useState(pool?.note??""),[job,setJob]=useState<number|"">(pool?.job?.id??""),a=useAction();
  return <form className="grid gap-3 sm:grid-cols-2" onSubmit={e=>{e.preventDefault();void a.act(async()=>{const body={name,note,job:job||null};await (pool?put(`/pools/${pool.id}`,body):post("/pools",body));if(!pool){setName("");setNote("")}done();return "Saved."})}}>
    <Text label="Name" value={name} change={setName} maxLength={60}/><JobPick jobs={jobs.data} value={job} change={setJob} none="No vacancy" label="Vacancy (optional)"/><div className="sm:col-span-2"><Text label="Note for the team" value={note} change={setNote} rows={2} maxLength={1000}/></div><div><Button className={primary} disabled={!name.trim()||a.busy}>{pool?"Save":"Create pool"}</Button></div><ActionState {...a}/></form>;
}
function All({open}:{open:(id:number)=>void}) {
  const {data,error,busy,reload}=useLoad(()=>hget<Pool[]>("/pools"),"pools");
  return <><details className={panel}><summary className="cursor-pointer font-semibold">New talent pool</summary><div className="mt-3"><PoolForm done={()=>void reload()}/></div></details><LoadState error={error} loading={!data&&busy&&"Loading"} retry={()=>void reload()}/>
    {!!data?.length&&<div className={frame+" divide-y divide-line"}>{data.map(p=><article key={p.id} className="flex flex-wrap items-center justify-between gap-4 px-5 py-4"><div className="min-w-0 space-y-0.5"><h2 className="font-semibold text-[15px] tracking-[-0.01em]">{p.name}</h2>{p.note&&<p className="text-sm">{p.note}</p>}<p className={muted}>{plural(p.people,"candidate")}{p.job&&` · ${p.job.title}`}{p.by&&!p.saved&&` · by ${p.by}`}</p></div><button type="button" className={button.secondary} onClick={()=>open(p.id)}>Open</button></article>)}</div>}</>;
}
function PoolDetail({id,back}:{id:number;back:()=>void}) {
  const [tag,setTag]=useState(""),[text,setText]=useState(""),[applied,setApplied]=useState(""),[page,setPage]=useState(1),nav=useNavigate(),a=useAction();
  const {data,error,busy,reload}=useLoad(()=>hget<Detail>(`/pools/${id}?page=${page}&text=${encodeURIComponent(applied)}${tag&&`&tag=${encodeURIComponent(tag)}`}`),`${id}${tag}${applied}${page}`);
  return <><BackButton onClick={back}>All pools</BackButton><LoadState error={error} loading={!data&&busy&&"Loading"} retry={()=>void reload()}/>{data&&<><section className={panel+" space-y-3"}><h2 className="font-semibold text-[15px] tracking-[-0.01em]">{data.name}</h2>{data.note&&<p className="text-sm">{data.note}</p>}<p className={muted}>{plural(data.total,"candidate")}{data.job&&` · for ${data.job.title}`}{data.unavailable>0&&` · ${plural(data.unavailable,"entry")} no longer shared with you`}</p>
      <form className="flex flex-wrap items-end gap-3" onSubmit={e=>{e.preventDefault();setPage(1);setApplied(text)}}><Text label="Filter" value={text} change={setText} maxLength={80}/><Pick label="Tag" value={tag} change={v=>{setTag(v);setPage(1)}}><option value="">All tags</option>{data.tags.map(t=><option key={t}>{t}</option>)}</Pick><Button variant="outline">Apply</Button></form>
      <details><summary className="cursor-pointer text-sm font-medium">Edit pool and history</summary><div className="mt-3 space-y-3"><PoolForm pool={data} done={()=>void reload()}/>{!data.saved&&<Confirm ask="Delete this pool? The candidates are not affected." destructive run={()=>void a.act(async()=>{await del(`/pools/${id}`);back()})}>Delete pool</Confirm>}<ul className={muted}>{data.history.map((h,i)=><li key={i}>{when(h.at)}: {h.action}{h.by&&` by ${h.by}`}</li>)}</ul></div></details></section>
    <ActionState {...a}/>{data.candidates.length?data.candidates.map(c=><CandidateCard key={c.id} c={c} open={()=>nav(`/company/talent?candidate=${c.id}${data.job?`&job=${data.job.id}`:""}`)}><div className={inset+" !p-3 text-sm"}>{c.note?<p className="whitespace-pre-wrap">{c.note}</p>:<p className={muted}>No note</p>}<p className="mt-1 flex flex-wrap gap-2">{c.tags.map(t=><Badge key={t}>{t}</Badge>)}</p>
      <Edit note={c.note} tags={c.tags} save={async body=>{await put(`/pools/${id}/candidates/${c.id}`,body);await reload()}}/></div><Confirm ask="Remove from this pool?" run={()=>void a.act(async()=>{await del(`/pools/${id}/candidates/${c.id}`);await reload()})}>Remove</Confirm></CandidateCard>):<Empty>No candidate here. Open a profile in Discover Talent and add it to this pool.</Empty>}<Pager {...data} go={setPage}/></>}</>;
}
function Edit({note,tags,save}:{note:string;tags:string[];save:(b:{note:string;tags:string[]})=>Promise<void>}) {
  const [n,setN]=useState(note),[t,setT]=useState(tags.join(", ")),a=useAction();
  return <details className="mt-2"><summary className="cursor-pointer">Edit note and tags</summary><form className="mt-2 space-y-2" onSubmit={e=>{e.preventDefault();void a.act(async()=>{await save({note:n,tags:words(t)});return "Saved."})}}><Text label="Internal note" value={n} change={setN} rows={2} maxLength={1000}/><Text label="Tags" value={t} change={setT}/><Button size="sm" variant="outline" disabled={a.busy}>Save</Button><ActionState {...a}/></form></details>;
}
