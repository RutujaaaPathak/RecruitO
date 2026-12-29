import {Panel,PanelHeader,Tag,type Tone} from "../../../components/system";
import {LoadState,day,get,lines,source,useLoad} from "./shared";

type Skill={skill:string;classification:string;reason:string;claims:string[];assessment:{status:string;sources:string[]}|null;knowledge:{probability:number;concepts:number}|null;independent:number;
  evidence:{id:number;source:string;classification:string;project:string|null;repository:string|null;path:string|null;start:number|null;end:number|null;commit:string|null;method:string;observed:string;explanation:string;limitation:string}[]};
const tone:Record<string,Tone>={Demonstrated:"good","Assessment-supported":"good","Partially demonstrated":"info",Detected:"info","Requires further verification":"warn"};
const order=["Assessment-supported","Demonstrated","Partially demonstrated","Requires further verification","Detected","Self-reported","Insufficient evidence"];

/** Only what is known about a skill. A missing assessment is not listed as if it were a result. */
const known=(s:Skill)=>[s.claims.length?"Listed in "+s.claims.join(", "):"Not on your profile or resume",s.assessment&&`Assessment: ${s.assessment.status} (${s.assessment.sources.join(", ")})`,
  s.knowledge&&`Estimated knowledge ${Math.round(100*s.knowledge.probability)}% over ${s.knowledge.concepts} concept${s.knowledge.concepts===1?"":"s"}`,s.independent>0&&`${s.independent} separate practical result${s.independent===1?"":"s"}`].filter(Boolean).join(" · ");

export function Skills({project}:{project?:number}) {
  const path="/skills"+(project?"?project="+project:"");
  const {data,error,reload}=useLoad(()=>get<{rules:string[];skills:Skill[]}>(path),path);
  const skills=[...(data?.skills??[])].sort((a,b)=>a.skill.localeCompare(b.skill));
  const groups=[...new Set([...order,...skills.map(s=>s.classification)])].map(name=>({name,items:skills.filter(s=>s.classification===name)})).filter(g=>g.items.length);
  return <Panel aria-labelledby="skill-evidence"><PanelHeader id="skill-evidence" title="Skill evidence"/>
    <div className="space-y-3 px-5 pb-5 text-sm"><p className="max-w-[72ch] text-soft">What supports each of your skills. Only you can see this. Practical work and assessments are shown separately, and a repository alone never verifies a skill.</p>
      {data&&<details><summary className="rc-focus w-fit cursor-pointer rounded font-medium text-brand-ink">How a label is chosen</summary><ul className="mt-2 list-disc space-y-1 pl-5 text-soft">{data.rules.map(r=><li key={r}>{r}</li>)}</ul></details>}
      <LoadState error={error} loading={!data&&"Combining your evidence…"} retry={reload}/>{data&&!skills.length&&<p>{project?"No skill evidence from this project yet. Submit a milestone, link a repository or take a viva.":"No skills yet. Add skills to your profile, start a project or take an assessment."}</p>}</div>
    {groups.map(g=>{const same=g.items.every(s=>s.reason===g.items[0].reason);return <section key={g.name} aria-label={g.name} className="border-t border-line px-5 py-4 text-sm">
      <h3 className="flex items-center gap-2 text-sm tracking-normal"><Tag tone={tone[g.name]}>{g.name}</Tag><span className="font-normal text-soft">{g.items.length} skill{g.items.length===1?"":"s"}</span></h3>
      {same&&<p className="mt-1.5 text-soft">{g.items[0].reason}</p>}
      <ul className="mt-2 divide-y divide-line">{g.items.map(s=><li key={s.skill} className="grid gap-x-6 gap-y-1 py-2.5 sm:grid-cols-[180px_minmax(0,1fr)]"><p className="font-medium">{s.skill}</p>
        <div className="space-y-1.5">{!same&&<p>{s.reason}</p>}<p className="text-soft">{known(s)}</p>
          {s.evidence.length>0&&<details><summary className="rc-focus w-fit cursor-pointer rounded font-medium text-brand-ink">Practical evidence ({s.evidence.length})</summary><ul className="mt-2 space-y-3">{s.evidence.map(e=>{const url=source(e.repository,e.commit,e.path);return <li key={e.id} className="space-y-1 border-l-2 border-line pl-3"><p><Tag tone={tone[e.classification]}>{e.classification}</Tag> {e.explanation}</p>
            {e.path&&<p>{url?<a className="underline" href={url} target="_blank" rel="noreferrer">{e.path}{lines(e)}</a>:e.path}{e.commit&&` · commit ${e.commit.slice(0,10)}`}</p>}<p className="text-soft">{[e.method,e.project,e.repository,day(e.observed)].filter(Boolean).join(" · ")}</p><p className="text-soft">Limitation: {e.limitation}</p></li>})}</ul></details>}</div></li>)}</ul></section>})}
  </Panel>;
}
