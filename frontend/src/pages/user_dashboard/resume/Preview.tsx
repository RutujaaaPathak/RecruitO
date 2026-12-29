import type {Content,Item,Kind,Template} from "./shared";

const looks={classic:"font-serif text-[13px] leading-snug",modern:"font-sans text-[13px] leading-normal",compact:"font-sans text-[11.5px] leading-tight"};
const dates=(i:Item)=>[i.start,i.end].filter(Boolean).join(" - ");

/** The same order and wording as the exported file. Page breaks appear in the export only. */
export function Preview({content,template,kinds}:{content:Content;template:Template;kinds:Record<Kind,string>}) {
  const c=content.contact,blue=template==="modern",center=template==="classic"?" text-center":"";
  const line=[c.email,c.phone,c.location,...c.links].filter(Boolean).join(" | ");
  return <article aria-label="Resume preview" className={"rounded-lg border border-slate-300 bg-white p-6 text-[#111111] shadow-sm [overflow-wrap:anywhere] "+looks[template]}>
    <p className={"text-xl font-bold"+center} style={{color:blue?"#1F3A5F":undefined}}>{c.name||"Your name"}</p>{c.headline&&<p className={center}>{c.headline}</p>}{line&&<p className={center}>{line}</p>}
    {content.sections.filter(s=>s.visible&&s.items.some(i=>i.title||i.subtitle||i.text||i.bullets.some(b=>b.trim())||i.tags.length)).map(s=><section key={s.id} className="mt-3">
      <h3 className={"font-bold "+(template==="compact"?"":"border-b border-current")} style={{color:blue?"#1F3A5F":undefined}}>{s.title||kinds[s.kind]}</h3>
      {s.items.map(i=>{const head=s.kind==="skills"?"":[i.title,i.subtitle,i.place,dates(i),i.link].filter(Boolean);return <div key={i.id} className="mt-1">
        {head&&head.length>0&&<p><b>{head[0]}</b>{head.length>1&&" | "+head.slice(1).join(" | ")}</p>}
        {s.kind==="skills"&&i.tags.length>0&&<p>{i.title&&<b>{i.title}: </b>}{i.tags.join(", ")}</p>}{i.text&&<p className="whitespace-pre-wrap">{i.text}</p>}
        {i.bullets.some(b=>b.trim())&&<ul className="list-disc pl-5">{i.bullets.filter(b=>b.trim()).map((b,n)=><li key={n}>{b}</li>)}</ul>}
        {s.kind!=="skills"&&i.tags.length>0&&<p>Technologies: {i.tags.join(", ")}</p>}</div>})}</section>)}
  </article>;
}
