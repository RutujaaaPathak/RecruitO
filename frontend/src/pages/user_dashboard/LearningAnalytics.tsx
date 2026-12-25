import {useState,type ReactElement} from "react";
import {Bar,BarChart,CartesianGrid,Line,LineChart,ResponsiveContainer,Tooltip,XAxis,YAxis} from "recharts";
import {Button} from "@/components/ui/button";
import {api} from "../../lib/api";
import {Badge,LoadState,day,field,hours,inset,muted,panel,percent,useLoad,type Navigate} from "./learningShared";
import {Measures,type Insights} from "./LearningOverview";

const plot="text-indigo-600 dark:text-indigo-400 [&_.recharts-text]:fill-slate-600 dark:[&_.recharts-text]:fill-slate-300";
const axis={fontSize:12,tickLine:false,axisLine:false} as const;
const tip={contentStyle:{background:"var(--popover)",color:"var(--popover-foreground)",border:"1px solid var(--border)",borderRadius:12,fontSize:13},
  itemStyle:{color:"var(--popover-foreground)"},cursor:{fill:"var(--muted)",opacity:.5}};
const short=(d:string)=>new Date(d.slice(0,10)+"T00:00:00").toLocaleDateString(undefined,{month:"short",day:"numeric"});

function Chart({title,note,height=220,children}:{title:string;note:string;height?:number;children:ReactElement}) {
  return <figure className={panel+" min-w-0 space-y-3"}><figcaption><h3 className="font-semibold">{title}</h3><p className={muted}>{note}</p></figcaption>
    <div className={plot}><ResponsiveContainer width="100%" height={height}>{children}</ResponsiveContainer></div></figure>;
}

export default function LearningAnalytics({path,go}:{path:string;go:Navigate}) {
  const {data,error,busy,reload}=useLoad(()=>api.get<Insights|null>(path+"/insights"),path);
  const [picked,pick]=useState("");
  if(!data) return <section className={panel}><h2 className="text-xl font-semibold">Learning analytics</h2><LoadState error={error} loading={busy && "Loading analytics..."} retry={reload}/></section>;
  const seen=data.concepts.filter(c=>c.answers).sort((a,b)=>a.probability-b.probability);
  const concept=seen.find(c=>c.concept===picked)??seen.find(c=>c.history.length>1)??seen[0];
  const skills=data.skills.filter(s=>s.probability!==null).map(s=>({name:s.skill,value:Math.round(s.probability!*100),assessed:`${s.assessed} of ${s.concepts}`}));
  const accuracy=data.weeks.filter(w=>w.accuracy!==null);
  const study=data.weeks.filter(w=>w.minutes>0);
  const {forecast:f,compliance:c,improvement:i}=data;
  return <div className="space-y-5">
    <section className={panel+" space-y-3"}><h2 className="text-xl font-semibold">Learning analytics</h2><Measures data={data}/></section>
    <div className="grid gap-5 md:grid-cols-3">
      <section className={panel+" space-y-1 text-sm"}><h3 className="font-semibold">Completion forecast</h3>
        <p>Schedule finishes {day(f.planned)}. Target {day(f.target)}.</p>
        <p>{f.finish?`At your recent ${hours(f.weekly!)} per week you would finish around ${day(f.finish)}.`:"No pace forecast yet."}</p><p className={muted}>{f.reason} {hours(f.remaining)} of work remain.</p></section>
      <section className={panel+" space-y-1 text-sm"}><h3 className="font-semibold">Revision compliance</h3>
        <p>{c.percent===null?"No review has come due yet.":`${c.percent}% done within a day of the due date.`}</p>
        <p className={muted}>{c.on_time} on time · {c.late} late · {c.waiting} waiting · {c.postponed} postponed</p></section>
      <section className={panel+" space-y-1 text-sm"}><h3 className="font-semibold">Improvement</h3>
        <p>{i.estimate===null?"Needs concepts with at least 3 answers.":`Estimated knowledge changed by ${Math.round(i.estimate*100)} points on average across ${i.concepts} concepts.`}</p>
        <p className={muted}>{i.accuracy===null?"Accuracy change needs 6 answers on one concept.":`Accuracy changed by ${Math.round(i.accuracy)} points between the first and second half of your answers.`}</p></section>
    </div>
    {!seen.length?<section className={panel+" space-y-3"}><p>No eligible answers yet. Charts appear after your first quiz or adaptive practice.</p><Button onClick={()=>go("practice")}>Open Adaptive Practice</Button></section>:<>
      <div className="grid gap-5 lg:grid-cols-2">
        {!!skills.length && <Chart title="Estimated knowledge by skill" note="Average over concepts with at least 3 answers." height={Math.max(120,skills.length*38+40)}>
          <BarChart data={skills} layout="vertical" margin={{left:0,right:16}}><CartesianGrid horizontal={false} stroke="currentColor" strokeOpacity={.18}/>
            <XAxis type="number" domain={[0,100]} unit="%" {...axis}/><YAxis type="category" dataKey="name" width={116} {...axis}/>
            <Tooltip {...tip} formatter={(v,_,p)=>[`${v}% · ${p.payload.assessed} concepts assessed`,"Estimate"]}/><Bar dataKey="value" name="Estimate" fill="currentColor" barSize={14} radius={[0,4,4,0]} isAnimationActive={false}/></BarChart></Chart>}
        {accuracy.length>1 && <Chart title="Answer accuracy by week" note="Share of eligible answers that were correct.">
          <LineChart data={accuracy} margin={{left:-16,right:16,top:8}}><CartesianGrid vertical={false} stroke="currentColor" strokeOpacity={.18}/>
            <XAxis dataKey="end" tickFormatter={short} {...axis}/><YAxis domain={[0,100]} unit="%" {...axis}/>
            <Tooltip {...tip} labelFormatter={v=>"Week to "+day(String(v))} formatter={(v,_,p)=>[`${v}% of ${p.payload.answers} answers`,"Accuracy"]}/>
            <Line dataKey="accuracy" name="Accuracy" stroke="currentColor" strokeWidth={2} dot={{r:4,fill:"currentColor"}} isAnimationActive={false}/></LineChart></Chart>}
        {!!study.length && <Chart title="Study time by week" note="Minutes of roadmap sessions marked complete.">
          <BarChart data={data.weeks} margin={{left:-16,right:16,top:8}}><CartesianGrid vertical={false} stroke="currentColor" strokeOpacity={.18}/>
            <XAxis dataKey="end" tickFormatter={short} {...axis}/><YAxis allowDecimals={false} {...axis}/>
            <Tooltip {...tip} labelFormatter={v=>"Week to "+day(String(v))} formatter={v=>[v+" min","Study time"]}/><Bar dataKey="minutes" name="Study time" fill="currentColor" maxBarSize={28} radius={[4,4,0,0]} isAnimationActive={false}/></BarChart></Chart>}
        {!!data.workload.length && <Chart title="Revision workload" note="Concepts due over the next two weeks. Today includes overdue ones.">
          <BarChart data={data.workload} margin={{left:-16,right:16,top:8}}><CartesianGrid vertical={false} stroke="currentColor" strokeOpacity={.18}/>
            <XAxis dataKey="day" tickFormatter={short} {...axis}/><YAxis allowDecimals={false} {...axis}/>
            <Tooltip {...tip} labelFormatter={v=>day(String(v))} formatter={v=>[v,"Due"]}/><Bar dataKey="count" name="Due" fill="currentColor" maxBarSize={28} radius={[4,4,0,0]} isAnimationActive={false}/></BarChart></Chart>}
      </div>
      {concept && <section className={panel+" space-y-3"}>
        <label className="block max-w-sm text-sm font-medium">Concept history<select className={field} value={concept.concept} onChange={e=>pick(e.target.value)}>{seen.map(s=><option key={s.concept} value={s.concept}>{s.skill} · {s.name}</option>)}</select></label>
        <p className="text-sm">{concept.advice}</p>
        {concept.history.length>1 && <div className={plot}><ResponsiveContainer width="100%" height={220}>
          <LineChart data={concept.history.map((h,n)=>({...h,n:n+1,value:Math.round(h.probability*100)}))} margin={{left:-16,right:16,top:8}}><CartesianGrid vertical={false} stroke="currentColor" strokeOpacity={.18}/>
            <XAxis dataKey="n" {...axis}/><YAxis domain={[0,100]} unit="%" {...axis}/>
            <Tooltip {...tip} labelFormatter={v=>"Answer "+v} formatter={(v,_,p)=>[`${v}% after a ${p.payload.correct?"correct":"wrong"} ${p.payload.level} answer on ${day(p.payload.at)}`,"Estimate"]}/>
            <Line dataKey="value" name="Estimate" stroke="currentColor" strokeWidth={2} dot={{r:4,fill:"currentColor"}} isAnimationActive={false}/></LineChart></ResponsiveContainer></div>}
      </section>}
      <section className={panel+" space-y-3"}><h3 className="font-semibold">Accuracy by difficulty</h3>
        {data.levels.map(l=><p key={l.level} className="text-sm">{l.level} · {l.correct} of {l.answers} correct · {l.accuracy}%</p>)}</section>
      <section className={panel+" space-y-3"}><h3 className="font-semibold">All assessed concepts</h3>
        <div className="overflow-x-auto"><table className="w-full min-w-[36rem] text-left text-sm"><thead><tr className={muted}>{["Concept","Status","Correct","Estimate","Change",""].map(h=><th key={h} className="py-2 pr-3">{h}</th>)}</tr></thead>
          <tbody>{seen.map(s=><tr key={s.concept} className="border-t border-slate-200 dark:border-white/10"><td className="py-2 pr-3">{s.name}<br/><span className={muted}>{s.skill}</span></td>
            <td className="pr-3"><Badge tone={s.status}>{s.status}</Badge>{s.recurring && <span className={muted}> Recurring misses</span>}</td><td className="pr-3">{s.correct} of {s.answers}</td><td className="pr-3">{percent(s.probability)}</td>
            <td className="pr-3">{s.change===null?"None yet":(s.change>=0?"+":"")+Math.round(s.change*100)+" points"}</td><td><Button size="sm" variant="outline" onClick={()=>go("practice",{topic:s.skill,concept:s.concept})}>Practise</Button></td></tr>)}</tbody></table></div></section>
    </>}
    <p className={inset+" "+muted}>Estimates come from Bayesian Knowledge Tracing with {data.model.source==="heuristic"?"documented default parameters that were not fitted to real learners":"fitted parameters"} ({data.model.version}). They guide practice and are not a certificate of skill.</p>
  </div>;
}
