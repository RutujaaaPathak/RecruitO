import { Panel, PanelHeader, Tag, type Tone } from "../../../components/system";
import { button } from "../../../components/system/styles";
import type { Focus } from "../Knowledge";
import type { Selection } from "../LearningResources";
import { count, inHours, type Analysis } from "./types";

const groups:[string,string,string,Tone][]=[
  ["Missing","To learn","Not found in your profile, resume, projects or practice.","warn"],
  ["Improve","To improve","Your practice so far does not fully show these yet.","warn"],
  ["Verify","To confirm","You listed these, but no scored practice shows them yet.","info"],
  ["Demonstrated","Shown in practice","Your scored practice supports these.","good"],
  ["Optional advanced","Optional","Advanced topics you chose to include.","neutral"],
];

/** Every skill the role needs, grouped by what the candidate has shown so far. */
export function Skills({data,open,test}:{data:Analysis;test?:(s:Focus)=>void;open?:(s:Selection)=>void}) {
  const {profile,topics,postings,goal}=data, facts=new Map(Object.entries(profile.skills).map(([n,v])=>[n.toLowerCase(),v]));
  const needed=new Set(topics.map(t=>t.name.toLowerCase())), other=Object.keys(profile.skills).filter(n=>!needed.has(n.toLowerCase()));
  const practice=Object.entries(profile.practice);
  return <Panel aria-labelledby="skills">
    <PanelHeader id="skills" title={`Skills for ${goal.role}`}/>
    <p className="px-5 pb-4 text-sm text-soft">Listing a skill is not proof of it, so practice results are shown separately. Company assessments are not used here.</p>
    {groups.map(([gap,name,text,tone])=>{
      const mine=topics.filter(t=>t.gap===gap);
      return !!mine.length && <section key={gap} aria-label={name} className="border-t border-line px-5 py-4">
        <h3 className="flex items-center gap-2 text-sm tracking-normal"><Tag tone={tone}>{name}</Tag><span className="font-normal text-soft">{count(mine.length,"skill")}</span></h3>
        <p className="mt-1.5 text-sm text-soft">{text}</p>
        <div className="mt-2 grid items-start gap-x-8 md:grid-cols-2">{mine.map(t=>{
          const fact=facts.get(t.name.toLowerCase()), from=fact?[...new Set([...fact.claims,...fact.sources])]:[];
          return <details key={t.name} className="border-b border-line text-sm open:pb-3">
            <summary className="rc-focus cursor-pointer rounded py-2.5"><span className="font-medium">{t.name}</span><span className="text-faint"> {inHours(t.minutes)}</span></summary>
            <div className="space-y-2 pl-4 text-soft"><p>{t.reason}</p><p><strong className="font-medium text-ink">Level to reach:</strong> {t.target}</p>
              <p><strong className="font-medium text-ink">Learn first:</strong> {t.prerequisites.join(", ")||"nothing"}</p>
              {!!from.length && <p><strong className="font-medium text-ink">Found in:</strong> {from.join(", ")}</p>}
              <p>{t.category} · {t.difficulty} · Importance {t.importance} of 5{postings?` · In ${t.demand} of ${postings} matching jobs`:""}</p>
              {(open||test) && <div className="flex flex-wrap gap-2 pt-1">{open && <button type="button" className={button.small} onClick={()=>open({topic:t.name})}>Topic resources</button>}
                {test && <button type="button" className={button.small} onClick={()=>test({topic:t.name})}>Test Your Knowledge</button>}</div>}</div>
          </details>;})}</div>
      </section>;
    })}
    <div className="space-y-1.5 border-t border-line px-5 py-4 text-sm text-soft">
      <p>{practice.length?"Your practice averages: "+practice.map(([n,v])=>`${n} ${v.average}% (${v.count} scored)`).join(", ")+".":"No scored practice yet."}</p>
      {!!other.length && <p>Other skills you have, not needed for this plan: {other.join(", ")}.</p>}
      {!goal.advanced && !!data.optional.length && <p>Advanced topics left out of this plan: {data.optional.join(", ")}. Edit the goal to include them.</p>}
      <p>{postings?`Based on ${count(postings,"matching open job")} on RecruitO and the curriculum.`:"There are not enough matching jobs on RecruitO yet, so the plan uses the curriculum and your choices."}</p>
    </div>
  </Panel>;
}
