import {useCallback,useEffect,useRef,useState} from "react";
import {BookOpen,Bookmark,BookmarkCheck,Check,CirclePlay,ExternalLink,FileText,GraduationCap,ListVideo,NotebookPen,Sparkles,Star,type LucideIcon} from "lucide-react";
import {Notice,Placeholder,Tag} from "../../../components/system";
import {button} from "../../../components/system/styles";
import {cn} from "@/lib/utils";
import {api} from "../../../lib/api";
import {day,message} from "../learningShared";

type Progress={bookmarked:boolean;completed:boolean;rating:number|null};
type Kind="videos"|"documentation"|"tutorials"|"exercises";
type Resource=Progress&{
  id:number;title:string;topic:string;url:string|null;kind:string;minutes:number;
  level:string;language:string;cost:string;reason:string;exercise:string|null;
  provider:string|null;part:string|null;seconds:number|null;checked:string|null;
  origin:"curated"|"youtube"|"recruito";concept:string|null;facts:string[];tip:string|null;
};
type Results={items:Resource[];more:boolean;activity?:string;focus?:string|null;ai?:boolean;
  counts?:Record<Kind,number>;explained?:number|null;discovery?:boolean};
export type Selection={topic:string;task?:number;attempt?:number;concept?:string}|"saved";

const kinds:Record<string,{group:Kind;icon:LucideIcon;action:string}>={
  Video:{group:"videos",icon:CirclePlay,action:"Watch video"},
  Playlist:{group:"videos",icon:ListVideo,action:"Open playlist"},
  Documentation:{group:"documentation",icon:BookOpen,action:"Read documentation"},
  Article:{group:"documentation",icon:FileText,action:"Read article"},
  Tutorial:{group:"tutorials",icon:GraduationCap,action:"Open tutorial"},
  Course:{group:"tutorials",icon:GraduationCap,action:"Open course"},
  Exercise:{group:"exercises",icon:NotebookPen,action:"Open exercise"},
};
const filters:[Kind|"",string][]=[["","All"],["videos","Videos"],["documentation","Documentation and articles"],
  ["tutorials","Tutorials and courses"],["exercises","Practice exercises"]];

function runtime(seconds:number) {
  const h=Math.floor(seconds/3600),m=Math.floor(seconds%3600/60),s=seconds%60;
  return h?`${h} h ${m} min`:m?`${m} min ${s} s`:`${s} s`;
}

function Card({r,first,topic,shared,busy,update}:{r:Resource;first:boolean;topic:boolean;shared:string[];busy:boolean;update:(change:Partial<Progress>)=>void}) {
  const {icon:Icon,action,group}=kinds[r.kind]??kinds.Article;
  const link=r.url?.startsWith("https://")?r.url:undefined;
  const onYouTube=!!link&&new URL(link).hostname==="www.youtube.com";
  const provider=r.origin==="recruito"?"RecruitO practice":r.provider?(onYouTube?r.provider+" on YouTube":r.provider):onYouTube?"YouTube":null;
  const facts=r.facts.filter(f=>!shared.includes(f));
  const meta=[`${r.minutes} min of study`,r.level==="Unrated"?"level not rated":r.level,r.language==="Unknown"?"language not listed":r.language,r.cost];
  return <article aria-labelledby={"resource-"+r.id} className="flex gap-4 px-5 py-5">
    <span className={cn("grid size-10 shrink-0 place-items-center rounded-lg max-sm:hidden",r.completed?"bg-good-tint text-good":"bg-brand-tint text-brand-ink")}><Icon aria-hidden size={20}/></span>
    <div className="min-w-0 flex-1 space-y-3">
      <div>
        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1"><h3 id={"resource-"+r.id} className="text-base font-semibold leading-snug tracking-normal">{link?
          <a href={link} target="_blank" rel="noopener noreferrer" className="rc-focus rounded underline-offset-4 hover:underline">{r.title}
            <ExternalLink aria-hidden className="ml-1.5 inline size-4 align-[-2px] text-soft"/><span className="sr-only"> (opens in a new tab)</span></a>:r.title}</h3>
          {first&&<Tag tone="brand">Start here</Tag>}{topic&&<Tag>{r.topic}</Tag>}{r.origin==="youtube"&&<Tag tone="warn">Found on YouTube, not reviewed</Tag>}</div>
        {provider&&<p className="mt-0.5 text-sm text-soft">{provider}{r.part&&<>, part of {r.part}</>}</p>}
        <p className="mt-1 text-sm text-soft"><span className="font-medium text-ink">{r.kind}</span>
          {group==="videos"&&<> · <span>{r.kind==="Playlist"?"Playlist length":"Video length"}</span> {r.seconds?runtime(r.seconds):"not published"}</>} · {meta.join(" · ")}</p>
      </div>
      {r.exercise&&<p className="max-w-[72ch] text-[15px] leading-relaxed">{r.exercise}</p>}
      {facts.length>0&&<div className="max-w-[72ch] space-y-1 text-sm text-soft"><h4 className="sr-only">Why this resource</h4>{facts.map(f=><p key={f}>{f}</p>)}</div>}
      {r.tip&&<p className="max-w-[72ch] text-sm"><Sparkles aria-hidden className="mr-1.5 inline size-4 align-[-2px] text-brand-ink"/><span className="font-medium">AI explanation:</span> {r.tip}</p>}
      <div className="flex flex-wrap items-center gap-2">
        {link&&<a href={link} target="_blank" rel="noopener noreferrer" className={first?button.primary:button.secondary}>{action}<ExternalLink aria-hidden size={15}/><span className="sr-only"> (opens in a new tab)</span></a>}
        <button type="button" className={button.secondary} disabled={busy} aria-pressed={r.bookmarked} onClick={()=>update({bookmarked:!r.bookmarked})}>
          {r.bookmarked?<BookmarkCheck aria-hidden size={16}/>:<Bookmark aria-hidden size={16}/>}{r.bookmarked?"Remove bookmark":"Bookmark"}</button>
        <button type="button" className={cn(button.secondary,r.completed&&"border-good/40 bg-good-tint text-good hover:bg-good-tint")} disabled={busy} aria-pressed={r.completed} onClick={()=>update({completed:!r.completed})}>
          {r.completed&&<Check aria-hidden size={16}/>}{r.completed?"Completed":"Mark completed"}</button>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-1 text-sm text-soft">
        <div role="group" aria-label={"Usefulness of "+r.title} className="flex items-center"><span className="mr-1.5">Was it useful?</span>
          {[1,2,3,4,5].map(n=><button key={n} type="button" aria-label={"Rate "+n+" out of 5"} aria-pressed={r.rating===n} disabled={busy} onClick={()=>update({rating:n})} className="rc-focus rounded p-1.5 disabled:opacity-50">
            <Star aria-hidden className={cn("size-[18px]",n<=(r.rating??0)?"fill-warn text-warn":"text-faint")}/></button>)}</div>
        {r.checked&&<p className="text-xs">Link checked {day(r.checked)}</p>}
      </div>
    </div>
  </article>;
}

/** The resources for one topic, or everything the candidate bookmarked. Used on the page and in the pop-up. */
export function ResourceList({path,selection}:{path:string;selection:Selection}) {
  const top=useRef<HTMLDivElement>(null);
  const [kind,setKind]=useState<Kind|"">("");
  const [pages,setPages]=useState<Results[]>([]);
  const [page,setPage]=useState(0);
  const [known,setKnown]=useState<Record<Kind,number>>();
  const [error,setError]=useState("");
  const [notice,setNotice]=useState("");
  const [busy,setBusy]=useState(false);
  const [explaining,setExplaining]=useState(false);
  const [retry,setRetry]=useState(0);
  const saved=selection==="saved";
  const results=pages[page];
  const items=results?.items.filter(r=>!saved||!kind||kinds[r.kind]?.group===kind)??[];
  const counts=saved?results&&Object.fromEntries(filters.slice(1).map(([k])=>[k,results.items.filter(r=>kinds[r.kind]?.group===k).length])) as Record<Kind,number>:known;
  // A reason that is the same for everything on screen is said once, above the list.
  const shared=saved||items.length<2?[]:items[0].facts.filter(f=>items.every(r=>r.facts.includes(f)));
  const query=saved?"":kind;     // Saved items are filtered on this page, so a filter change does not reload them.
  const ask=useCallback((extra:object)=>api.post<Results>(path+"/resources",
    {...(selection==="saved"?{}:selection),...(query?{kind:query}:{}),...extra}),[path,selection,query]);
  useEffect(()=>{
    let active=true;
    setPages([]);setPage(0);setError("");setNotice("");
    async function load() {
      try {
        const data:Results=saved?{items:await api.get<Resource[]>("/career/resources/saved"),more:false}:await ask({});
        if(active) {setPages([data]);setKnown(data.counts)}
      } catch {
        if(active) setError("Could not load resources. Check your connection and try again.");
      }
    }
    void load();
    return ()=>{active=false};
  },[ask,saved,retry]);
  const turn=(to:number)=>{setPage(to);top.current?.scrollIntoView({block:"start"})};

  async function run(work:()=>Promise<void>,failure:string) {
    setBusy(true);setError("");setNotice("");
    try {
      await work();
    } catch(e) {
      setError(failure+(e instanceof Error&&e.message?" "+message(e):""));
    } finally {
      setBusy(false);
    }
  }
  const patch=(changes:Map<number,Partial<Resource>>)=>setPages(old=>old.map(p=>({...p,items:p.items
    .map(r=>changes.has(r.id)?{...r,...changes.get(r.id)}:r).filter(r=>!saved||r.bookmarked)})));
  const update=(id:number,change:Partial<Progress>)=>run(async()=>{
    await api.patch("/career/resources/"+id,change);
    patch(new Map([[id,change]]));
  },"Could not save this change. Please try the action again.");
  const next=()=>page+1<pages.length?turn(page+1):run(async()=>{
    // Send what was shown. A position would repeat or skip items after one is marked complete.
    const data=await ask({seen:pages.flatMap(p=>p.items.map(r=>r.id)).slice(-500)});
    setPages(old=>[...old,data]);
    turn(page+1);
  },"Could not load more resources. Please try again.");
  async function explain() {
    setExplaining(true);
    await run(async()=>{
      const data=await ask({explain:results!.items.map(r=>r.id)});
      patch(new Map(data.items.map(r=>[r.id,{facts:r.facts,tip:r.tip}])));
      if(!data.explained) setNotice("The AI explanation is unavailable right now. The reasons listed here come straight from your records. Try again in about 15 minutes.");
    },"Could not explain these resources. Please try again.");
    setExplaining(false);
  }

  return <div ref={top} className="scroll-mt-20">
    {!saved&&results&&(results.activity||results.focus||shared.length>0)&&<div className="max-w-[72ch] space-y-1.5 px-5 pt-4 text-sm text-soft">
      {results.activity&&<p className="text-[15px] text-ink">{results.activity}</p>}
      {results.focus&&<p><span className="font-medium text-ink">Focus:</span> {results.focus}</p>}
      {shared.length>0&&<p><span className="font-medium text-ink">Why these:</span> {shared.join(" ")}</p>}</div>}
    {(!saved||!!results?.items.length)&&<div role="group" aria-label="Filter by type" className="flex flex-wrap gap-2 px-5 py-4">{filters.map(([value,label])=>
      <button key={label} type="button" aria-pressed={kind===value} disabled={busy||!!value&&kind!==value&&counts?.[value]===0} onClick={()=>setKind(value)}
        className={cn(button.small,kind===value&&"border-brand bg-brand-tint text-brand-ink hover:bg-brand-tint")}>{label}{value&&counts?` (${counts[value]})`:""}</button>)}</div>}
    <div className="space-y-3 px-5 empty:hidden [&:not(:empty)]:pb-4">
      {error&&<Notice tone="bad">{error} {!results&&<button type="button" className="rc-focus rounded font-medium underline underline-offset-4" onClick={()=>setRetry(n=>n+1)}>Retry</button>}</Notice>}
      {notice&&<Notice>{notice}</Notice>}
      {!results&&!error&&<><p role="status" className="sr-only">Finding learning resources...</p><Placeholder className="h-40"/><Placeholder className="h-40"/><Placeholder className="h-40"/></>}
      {results&&!items.length&&(saved&&!kind?<div className="py-8 text-center"><p className="font-medium">Nothing saved yet</p><p className="mt-1 text-sm text-soft">Bookmark a resource and it stays here, also when your roadmap changes.</p></div>
        :<p className="text-sm">{kind?"No items of this type here. Choose another filter.":"No more matches available."}</p>)}
    </div>
    {items.length>0&&<div className="divide-y divide-line border-t border-line">{items.map((r,i)=><Card key={r.id} r={r} first={!saved&&page===0&&i===0&&!r.completed} topic={saved} shared={shared} busy={busy} update={change=>void update(r.id,change)}/>)}</div>}
    {results&&!saved&&<div className="space-y-3 border-t border-line px-5 py-4">
      {(page>0||results.more)&&<div className="flex flex-wrap gap-2">
        {page>0&&<button type="button" className={button.secondary} disabled={busy} onClick={()=>turn(page-1)}>Previous</button>}
        {results.more&&<button type="button" className={button.secondary} disabled={busy} onClick={()=>void next()}>Show alternatives</button>}</div>}
      {results.ai&&!!items.length&&<div className="flex flex-wrap items-center gap-3"><button type="button" className={button.secondary} disabled={busy} onClick={()=>void explain()}><Sparkles aria-hidden size={16}/>{explaining?"Explaining...":"Explain with AI"}</button>
        <span className="text-xs text-soft">Sends the reasons shown, including your practice figures, to the AI provider.</span></div>}
      <p className="text-xs text-soft">{results.discovery?"Items marked Found on YouTube came from a live search and were not reviewed. The others come from the RecruitO library."
        :"These come from the RecruitO library."} Completing a resource does not change your roadmap progress.</p>
    </div>}
  </div>;
}
