import { useState, type FormEvent, type ReactNode } from "react";
import { Panel } from "../../../components/system";
import { button, check, field, heading, label } from "../../../components/system/styles";
import { cn } from "@/lib/utils";
import type { Catalog, Goal, Profile, Settings } from "./types";

const list=(s:string)=>Array.from(new Set(s.split(",").map(v=>v.trim()).filter(Boolean)));
// The server accepts targets from the UTC day and plans on the local day, so offer the later one.
const today=()=>{const d=new Date();return [d.toISOString().slice(0,10),d.toLocaleDateString("sv")].sort()[1]};

function Part({title,text,children}:{title:string;text?:string;children:ReactNode}) {
  return <section className="space-y-4 border-t border-line px-5 py-5 first:border-t-0">
    <div><h3 className={heading}>{title}</h3>{text && <p className="mt-1 text-sm text-soft">{text}</p>}</div>
    <div className="grid gap-4 sm:grid-cols-2">{children}</div>
  </section>;
}
function Field({name,hint,wide,children}:{name:string;hint?:string;wide?:boolean;children:ReactNode}) {
  return <label className={wide?"sm:col-span-2":undefined}><span className={label}>{name}</span>{children}{hint && <span className="mt-1.5 block text-xs text-faint">{hint}</span>}</label>;
}

export function GoalForm({initial,catalog,detected,save,cancel}:{
  initial?:Goal; catalog:Catalog; detected:Profile; save:(s:Settings)=>void; cancel:()=>void;
}) {
  const [role,setRole]=useState(initial ? (catalog.roles.includes(initial.role)?initial.role:"Custom") : "");
  const [excluded,setExcluded]=useState(initial?.excluded ?? []);
  const [ai,setAI]=useState(initial?.ai ?? false);
  const options=(name:string,title:string,items:string[],value?:string)=>
    <Field name={title}><select className={field} name={name} defaultValue={value}>{items.map(x=><option key={x}>{x}</option>)}</select></Field>;
  function submit(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form=new FormData(event.currentTarget);
    const get=(k:string)=>String(form.get(k)??"").trim();
    save({role:role==="Custom"?get("custom"):role,level:get("level"),current:list(get("current")),
      technologies:list(get("technologies")),companies:list(get("companies")),target:get("target"),hours:+get("hours"),
      days:+get("days"),format:get("format"),language:get("language"),cost:get("cost"),
      objective:get("objective"),advanced:form.has("advanced"),ai,excluded});
  }
  const claims=Object.entries(detected.skills).filter(([,v])=>v.claims.length);
  return <Panel><form onSubmit={submit} aria-label={initial?"Edit career goal":"Set a career goal"}>
    <h2 className="px-5 py-4 text-xl font-semibold tracking-[-0.015em]">{initial?"Edit career goal":"Set a career goal"}</h2>
    <Part title="Your goal">
      <Field name="Target role"><select className={field} value={role} required onChange={e=>setRole(e.target.value)}>
        <option value="">Choose a career</option>{catalog.roles.map(r=><option key={r}>{r}</option>)}
      </select></Field>
      {role==="Custom" && <Field name="Custom career"><input className={field} name="custom" maxLength={100} required defaultValue={initial?.role}/></Field>}
      {options("level","Experience",["Beginner","Intermediate","Experienced"],initial?.level)}
      <Field name="What you want to achieve" wide><textarea name="objective" rows={2} className={field} minLength={2} maxLength={500} required defaultValue={initial?.objective} placeholder="For example: get a backend developer job"/></Field>
      <Field name="Target companies" hint="Optional. Separate names with commas."><input className={field} name="companies" defaultValue={initial?.companies.join(", ")}/></Field>
    </Part>
    <Part title="Your time">
      <Field name="Target date"><input name="target" className={field} type="date" required min={today()} defaultValue={initial?.target}/></Field>
      <div className="grid grid-cols-2 gap-4">
        <Field name="Hours per study day"><input name="hours" className={field} type="number" min=".5" max="12" step=".5" required defaultValue={initial?.hours??1}/></Field>
        <Field name="Study days per week"><input name="days" className={field} type="number" min="1" max="7" required defaultValue={initial?.days??5}/></Field>
      </div>
    </Part>
    <Part title="Your skills" text={claims.length?"Found in your profile, resume and projects. Untick a skill to leave it out of this goal.":detected.resume?"No skills were found in your profile or resume. Add them below.":"Upload a resume or add your skills below."}>
      {!!claims.length && <div className="flex flex-wrap gap-2 sm:col-span-2">{claims.map(([n,v])=>{
        const on=!excluded.includes(n);
        return <label key={n} title={"From: "+v.claims.join(", ")} className={cn("inline-flex min-h-9 cursor-pointer items-center gap-2 rounded-lg border px-3 text-sm",on?"border-transparent bg-brand-tint text-brand-ink":"border-line-strong text-soft")}>
          <input type="checkbox" className={check} checked={on} onChange={()=>setExcluded(old=>on?[...old,n]:old.filter(x=>x!==n))}/>{n}</label>;
      })}</div>}
      <Field name="Other skills you have" hint="Separate skills with commas."><input className={field} name="current" defaultValue={initial?.current.join(", ")}/></Field>
      <Field name="Technologies to include" hint={role==="Custom"?"Add the skills this role needs, separated by commas. Your path is built from them.":"Optional. Separate names with commas."}>
        <input className={field} name="technologies" list="catalog" required={role==="Custom"} defaultValue={initial?.technologies.join(", ")}/>
        <datalist id="catalog">{catalog.skills.map(n=><option key={n}>{n}</option>)}</datalist></Field>
      <label className="flex items-center gap-2.5 text-sm sm:col-span-2"><input name="advanced" type="checkbox" className={check} defaultChecked={initial?.advanced}/>Also schedule optional advanced topics</label>
    </Part>
    <Part title="How you learn">
      {options("format","Learning format",["Mixed","Reading","Video","Hands-on"],initial?.format)}
      {options("cost","Learning budget",["Free","Paid","Either"],initial?.cost)}
      <Field name="Preferred language"><input className={field} name="language" required maxLength={100} defaultValue={initial?.language??"English"}/></Field>
      <div className="space-y-2 sm:col-span-2">
        <label className="flex items-center gap-2.5 text-sm"><input type="checkbox" className={check} checked={ai} onChange={()=>setAI(!ai)}/>Use AI for coaching, resource suggestions and practice quizzes</label>
        <details className="text-sm text-soft"><summary className="rc-focus cursor-pointer rounded">What is shared when AI is on</summary>
          <p className="mt-2 max-w-[70ch]">Shared with the AI provider: public resource details, earlier quiz questions, the session number, a role from our list, the topic, the kind of skill gap and your learning preferences. When you ask for an AI explanation, topic names and your practice figures are sent too, such as answers correct, estimates and revision dates.</p>
          <p className="mt-2 max-w-[70ch]">Never shared: your resume, target companies, questions and personal text.</p></details>
      </div>
    </Part>
    <div className="flex flex-wrap gap-2 border-t border-line px-5 py-4"><button className={button.primary} type="submit">Save goal</button><button type="button" className={button.secondary} onClick={cancel}>Cancel</button></div>
  </form></Panel>;
}
