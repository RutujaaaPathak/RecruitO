import {Badge,LoadState,get,inset,muted,panel,plural,useLoad} from "./shared";

type Check={key:string;text:string;state:"met"|"unmet"|"unknown";detail:string|null;total:number|null;findings:{where:string;excerpt:string;tip:string}[]};
type Quality={met:number;known:number;words:number;notice:string;groups:{key:string;label:string;met:number;known:number;checks:Check[]}[];
  skills:{name:string;label:string;soft:boolean;listed:boolean;used:number;where:string[]}[];keywords:{word:string;count:number}[]};
const marks={met:["Good","Strong"],unmet:["Improve","Weak"],unknown:["Not checked",""]} as const;

export function Analysis({id,current}:{id:number;current:number}) {
  const {data,error,reload}=useLoad(()=>get<Quality>(`/versions/${id}/analysis`),`${id}:${current}`);
  if(!data) return <LoadState error={error} loading={!error&&"Checking this resume…"} retry={reload}/>;
  const list=(title:string,rows:Quality["skills"],note:string)=>rows.length>0&&<div><h4 className="font-medium">{title}</h4><p className={muted}>{note}</p><ul className="mt-2 flex flex-wrap gap-2">{rows.map(s=><li key={s.name}><Badge>{s.label}{s.where.length?` · ${s.where.join(", ")}`:""}</Badge></li>)}</ul></div>;
  const hard=data.skills.filter(s=>!s.soft);
  return <div className="space-y-4"><section className={panel+" space-y-2"}><h3 className="text-lg font-semibold">General resume quality: {data.met} of {data.known} checks met</h3><p className={muted}>{data.notice} To compare with a job, use Job match.</p></section>
    {data.groups.map(g=><section key={g.key} className={panel+" space-y-3"}><h3 className="font-semibold">{g.label} <span className={muted}>{g.known?`${g.met} of ${g.known}`:"nothing to check"}</span></h3>
      <ul className="space-y-3">{g.checks.map(c=><li key={c.key} className="text-sm"><p className="flex flex-wrap items-center gap-2"><Badge tone={marks[c.state][1]}>{marks[c.state][0]}</Badge>{c.text}{c.detail&&<span className={muted}>{c.detail}</span>}</p>
        {c.findings.length>0&&<details className="mt-1"><summary className="cursor-pointer">{c.total?`${c.findings.length} of ${c.total} to improve`:plural(c.findings.length,"place")+" to improve"}</summary><ul className="mt-2 space-y-2">{c.findings.map((f,i)=><li key={i} className={inset+" !p-3"}><p className={muted}>{f.where}</p>{f.excerpt&&<p>“{f.excerpt}”</p>}<p className="font-medium">{f.tip}</p></li>)}</ul></details>}</li>)}</ul></section>)}
    <section className={panel+" space-y-4"}><h3 className="font-semibold">Skills and keywords</h3>{list("Used in your work",hard.filter(s=>s.used>0),"Named in a role, project or activity.")}{list("Only listed",hard.filter(s=>!s.used),"Show where you used them, if you did.")}{list("Working style",data.skills.filter(s=>s.soft),"Words about how you work.")}
      {data.keywords.length>0&&<div><h4 className="font-medium">Words you repeat</h4><p className="text-sm">{data.keywords.map(k=>`${k.word} (${k.count})`).join(", ")}</p></div>}<p className={muted}>{data.words} words in total.</p></section></div>;
}
