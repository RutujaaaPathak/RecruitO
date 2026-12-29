import {ArrowDown,ArrowUp,Trash2} from "lucide-react";
import {useEffect,useState} from "react";
import {Button} from "@/components/ui/button";
import {api} from "../../../lib/api";
import {Preview} from "./Preview";
import {ActionState,blank,field,muted,panel,primary,quiet,root,useAction,type Content,type Detail,type Item,type Kind,type Overview,type Section,type Template} from "./shared";

type Field="title"|"subtitle"|"place"|"start"|"end"|"link"|"text"|"bullets"|"tags";
const work:Field[]=["title","subtitle","place","start","end","bullets"];
const fields:Record<Kind,Field[]>={summary:["text"],education:["title","subtitle","place","start","end","text"],skills:["title","tags"],experience:work,internships:work,projects:["title","link","start","end","text","bullets","tags"],
  certifications:["title","subtitle","end","link"],achievements:["bullets"],leadership:work,custom:["title","text","bullets"]};
const names:Record<Field,string>={title:"Title",subtitle:"Organization",place:"Place",start:"Start",end:"End",link:"Link",text:"Text",bullets:"Bullet points, one per line",tags:"Technologies, separated by commas"};
const special:Partial<Record<Kind,Partial<Record<Field,string>>>>={education:{title:"Degree",subtitle:"School or university"},skills:{title:"Group name, for example Languages",tags:"Skills, separated by commas"},experience:{title:"Role",subtitle:"Employer"},
  internships:{title:"Role",subtitle:"Employer"},projects:{title:"Project name"},certifications:{title:"Certificate",subtitle:"Issuer",end:"Date"}};
const move=<T,>(list:T[],n:number,by:number)=>{const out=[...list];const [x]=out.splice(n,1);out.splice(n+by,0,x);return out};

/** Keeps what is typed, so commas and empty lines do not jump while editing. */
function ListField({label,value,lines,change}:{label:string;value:string[];lines:boolean;change:(v:string[])=>void}) {
  const [text,setText]=useState(value.join(lines?"\n":", "));
  const edit=(v:string)=>{setText(v);change((lines?v.split("\n"):v.split(/,(?![^()]*\))/)).map(x=>x.trim()).filter(Boolean))};
  return <label className="block text-sm sm:col-span-2">{label}<textarea className={field} rows={lines?Math.min(8,Math.max(3,text.split("\n").length+1)):2} value={text} onChange={e=>edit(e.target.value)}/></label>;
}

function Order({name,n,count,go,remove}:{name:string;n:number;count:number;go:(by:number)=>void;remove:()=>void}) {
  return <div className="flex gap-1"><Button size="sm" variant="outline" aria-label={`Move ${name} up`} disabled={!n} onClick={()=>go(-1)}><ArrowUp/></Button><Button size="sm" variant="outline" aria-label={`Move ${name} down`} disabled={n===count-1} onClick={()=>go(1)}><ArrowDown/></Button>
    <Button size="sm" variant="outline" aria-label={`Remove ${name}`} onClick={remove}><Trash2/></Button></div>;
}

function Entry({item,kind,change}:{item:Item;kind:Kind;change:(i:Item)=>void}) {
  // Imported entries can hold details this section does not normally ask for. They stay visible.
  const shown=(Object.keys(names) as Field[]).filter(f=>fields[kind].includes(f)||item[f].length>0);
  const label=(f:Field)=>special[kind]?.[f]??names[f];
  return <div className="grid gap-3 sm:grid-cols-2">{shown.map(f=>f==="bullets"||f==="tags"?<ListField key={f} label={label(f)} lines={f==="bullets"} value={item[f]} change={v=>change({...item,[f]:v})}/>:
    f==="text"?<label key={f} className="block text-sm sm:col-span-2">{label(f)}<textarea className={field} rows={3} maxLength={4000} value={item.text} onChange={e=>change({...item,text:e.target.value})}/></label>:
    <label key={f} className="block text-sm">{label(f)}<input className={field} maxLength={f==="start"||f==="end"?40:300} value={item[f]} onChange={e=>change({...item,[f]:e.target.value})}/></label>)}</div>;
}

export function Builder({version,overview,saved,dirty}:{version:Detail;overview:Overview;saved:(v:Detail)=>void;dirty:(d:boolean)=>void}) {
  const [content,setContent]=useState<Content>(version.content);
  const [template,setTemplate]=useState<Template>(version.template);
  const [add,setAdd]=useState<Kind>("projects");
  const action=useAction();
  const changed=content!==version.content;
  useEffect(()=>{
    dirty(changed);
    if(!changed) return;
    const warn=(e:BeforeUnloadEvent)=>e.preventDefault();
    window.addEventListener("beforeunload",warn);
    return ()=>window.removeEventListener("beforeunload",warn);
  },[changed,dirty]);
  const contact=(k:keyof Content["contact"],v:string|string[])=>setContent({...content,contact:{...content.contact,[k]:v}});
  const sections=(list:Section[])=>setContent({...content,sections:list});
  const section=(id:string,next:Partial<Section>)=>sections(content.sections.map(s=>s.id===id?{...s,...next}:s));
  const save=()=>action.run("Saving",async()=>{saved(await api.put<Detail>(`${root}/versions/${version.id}`,{content,current:version.current}))});
  const look=(t:Template)=>{setTemplate(t);void action.run("Saving template",async()=>{await api.patch(`${root}/versions/${version.id}`,{template:t})})};
  return <div className="grid gap-5 xl:grid-cols-2">
    <div className="space-y-4">
      <section className={panel+" space-y-3"}><h3 className="font-semibold">Personal information</h3><div className="grid gap-3 sm:grid-cols-2">{([["name","Full name"],["headline","Headline"],["email","Email"],["phone","Phone"],["location","Location"]] as const).map(([k,l])=>
        <label key={k} className="block text-sm">{l}<input className={field} maxLength={k==="phone"?40:300} value={content.contact[k]} onChange={e=>contact(k,e.target.value)}/></label>)}
        <ListField label="Links, one per line" lines value={content.contact.links} change={v=>contact("links",v)}/></div></section>
      {content.sections.map((s,n)=>{const title=s.title||overview.kinds[s.kind];return <section key={s.id} className={panel+" space-y-3"} aria-label={title}>
        <div className="flex flex-wrap items-end justify-between gap-2"><label className="block flex-1 text-sm">Section heading<input className={field+" font-semibold"} maxLength={80} value={s.title} placeholder={overview.kinds[s.kind]} onChange={e=>section(s.id,{title:e.target.value})}/></label>
          <Order name={title} n={n} count={content.sections.length} go={by=>sections(move(content.sections,n,by))} remove={()=>{if(!s.items.length||window.confirm(`Remove the section ${title}? Earlier saved edits keep it.`)) sections(content.sections.filter(x=>x.id!==s.id))}}/></div>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={s.visible} onChange={e=>section(s.id,{visible:e.target.checked})}/>Show in the resume</label>
        {s.items.map((i,k)=><div key={i.id} className="space-y-2 rounded-lg border border-line p-3">{(s.items.length>1||s.kind!=="summary")&&<div className="flex items-center justify-between gap-2"><p className="text-sm font-medium">{i.title||`Entry ${k+1}`}</p>
          <Order name={i.title||`${title} entry ${k+1}`} n={k} count={s.items.length} go={by=>section(s.id,{items:move(s.items,k,by)})} remove={()=>section(s.id,{items:s.items.filter(x=>x.id!==i.id)})}/></div>}
          <Entry item={i} kind={s.kind} change={next=>section(s.id,{items:s.items.map(x=>x.id===i.id?next:x)})}/></div>)}
        {(s.kind!=="summary"||!s.items.length)&&s.items.length<40&&<Button size="sm" variant="outline" className={quiet} aria-label={`Add entry to ${title}`} onClick={()=>section(s.id,{items:[...s.items,blank()]})}>Add entry</Button>}</section>})}
      <section className={panel+" flex flex-wrap items-end gap-3"}><label className="block flex-1 text-sm">New section<select className={field} value={add} onChange={e=>setAdd(e.target.value as Kind)}>{(Object.entries(overview.kinds) as [Kind,string][]).map(([k,l])=><option key={k} value={k}>{k==="custom"?"Custom section":l}</option>)}</select></label>
        <Button variant="outline" className={quiet} disabled={content.sections.length>=20} onClick={()=>sections([...content.sections,{id:blank().id,kind:add,title:overview.kinds[add],visible:true,items:[blank()]}])}>Add section</Button></section>
    </div>
    <div className="space-y-3 xl:sticky xl:top-16 xl:self-start">
      <section className={panel+" space-y-3"}><div className="flex flex-wrap items-end gap-3"><label className="block flex-1 text-sm">Template<select className={field} value={template} disabled={!!action.busy} onChange={e=>look(e.target.value as Template)}>{overview.templates.map(t=><option key={t.key} value={t.key}>{t.label}</option>)}</select></label>
        <Button className={primary} disabled={!changed||!!action.busy} onClick={()=>void save()}>Save changes</Button><Button variant="outline" className={quiet} disabled={!changed||!!action.busy} onClick={()=>{if(window.confirm("Discard your unsaved changes?")) saved(version)}}>Discard</Button></div>
        <p className={muted}>{overview.templates.find(t=>t.key===template)?.note} {changed?"You have unsaved changes.":"All changes are saved."}</p><ActionState {...action}/></section>
      <Preview content={content} template={template} kinds={overview.kinds}/>
    </div></div>;
}
