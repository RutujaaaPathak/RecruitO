import { useState, type ReactNode } from "react";
import { Notice, Tag } from "../../../components/system";
import { button, check } from "../../../components/system/styles";
import { api } from "../../../lib/api";

type Plan = {
  summary: string; notice: string | null; generated_by: "llm" | "fallback";
  priority_skills: { skill: string; reason: string; priority: "high" | "medium" | "low" }[];
  learning_path: { step: string; detail: string }[];
  project_ideas: { title: string; description: string }[];
  resume_improvements: string[];
};

const Part = ({ title, children }: { title: string; children: ReactNode }) => <section><h4 className="text-sm font-semibold">{title}</h4><ul className="mt-2 space-y-2.5 text-sm text-soft">{children}</ul></section>;
const Line = ({ name, text, children }: { name: string; text: string; children?: ReactNode }) => <li><p className="flex flex-wrap items-center gap-2 font-medium text-ink">{name}{children}</p>{text && <p>{text}</p>}</li>;

/** Made only when asked for. The resume leaves RecruitO only with the box ticked. */
export function Recommendations({ id }: { id: number }) {
  const [plan, setPlan] = useState<Plan>(), [ai, setAi] = useState(false), [busy, setBusy] = useState(false), [error, setError] = useState("");
  const load = async () => {
    setBusy(true); setError("");
    try { setPlan(await api.get<Plan>(`/applications/${id}/career-recommendations?allow_ai=${ai}`)); }
    catch (e) { setError(e instanceof Error ? e.message : "The recommendations could not be made."); }
    finally { setBusy(false); }
  };
  return <section className="space-y-4"><div className="flex flex-wrap items-center gap-2"><h3 className="text-sm font-semibold">Career recommendations</h3>{plan && <Tag tone={plan.generated_by === "llm" ? "brand" : "neutral"}>{plan.generated_by === "llm" ? "Made with AI" : "Built-in rules"}</Tag>}</div>
    {error && <Notice tone="bad">{error}</Notice>}
    {plan ? <><p className="max-w-[70ch] text-sm text-soft">{plan.summary}</p>
      {plan.notice && plan.generated_by === "fallback" && ai && <Notice tone="warn">{plan.notice}</Notice>}
      <div className="grid gap-6 lg:grid-cols-2">
        {plan.priority_skills.length > 0 && <Part title="Skills to learn first">{plan.priority_skills.map(p => <Line key={p.skill} name={p.skill} text={p.reason}><Tag tone={p.priority === "high" ? "warn" : "neutral"}>{p.priority} priority</Tag></Line>)}</Part>}
        {plan.learning_path.length > 0 && <Part title="Learning path">{plan.learning_path.map((s, i) => <Line key={i} name={`${i + 1}. ${s.step}`} text={s.detail} />)}</Part>}
        {plan.project_ideas.length > 0 && <Part title="Project ideas">{plan.project_ideas.map(p => <Line key={p.title} name={p.title} text={p.description} />)}</Part>}
        {plan.resume_improvements.length > 0 && <Part title="Resume improvements">{plan.resume_improvements.map(t => <li key={t}>{t}</li>)}</Part>}
      </div></>
      : <><label className="flex max-w-[70ch] items-start gap-2.5 text-sm text-soft"><input type="checkbox" className={check + " mt-0.5"} checked={ai} disabled={busy} onChange={e => setAi(e.target.checked)} />Also use the external AI service. The resume text of this application is sent to it. Without this, built-in rules are used.</label>
        <button type="button" className={button.secondary} disabled={busy} onClick={() => void load()}>{busy ? "Preparing…" : "Get recommendations"}</button></>}
  </section>;
}
