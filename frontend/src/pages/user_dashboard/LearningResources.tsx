import {useCallback, useEffect, useRef, useState} from "react";
import {BookOpen, Bookmark, BookmarkCheck, Check, CirclePlay, Clock, ExternalLink, FileText, GraduationCap,
  ListVideo, NotebookPen, Sparkles, Star, Timer, type LucideIcon} from "lucide-react";
import {Button} from "@/components/ui/button";
import {api} from "../../lib/api";
import {Badge, day, message} from "./learningShared";

type Progress = {bookmarked:boolean; completed:boolean; rating:number|null};
type Kind = "videos"|"documentation"|"tutorials"|"exercises";
type Resource = Progress & {
  id:number; title:string; topic:string; url:string|null; kind:string; minutes:number;
  level:string; language:string; cost:string; reason:string; exercise:string|null;
  provider:string|null; part:string|null; seconds:number|null; checked:string|null;
  origin:"curated"|"youtube"|"recruito"; concept:string|null; facts:string[]; tip:string|null;
};
type Results = {items:Resource[]; more:boolean; activity?:string; focus?:string|null; ai?:boolean;
  counts?:Record<Kind,number>; explained?:number|null; discovery?:boolean};
export type Selection = {topic:string; task?:number;attempt?:number;concept?:string} | "saved";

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
  const h=Math.floor(seconds/3600), m=Math.floor(seconds%3600/60), s=seconds%60;
  return h?`${h} h ${m} min`:m?`${m} min ${s} s`:`${s} s`;
}

function Card({r,busy,update}:{r:Resource;busy:boolean;update:(change:Partial<Progress>)=>void}) {
  const {icon:Icon,action,group}=kinds[r.kind]??kinds.Article;
  const link=r.url?.startsWith("https://")?r.url:undefined;
  const onYouTube=!!link && new URL(link).hostname==="www.youtube.com";
  const provider=r.origin==="recruito"?"RecruitO practice":r.provider?(onYouTube?r.provider+" on YouTube":r.provider):onYouTube?"YouTube":null;
  return <article aria-labelledby={"resource-"+r.id} className="space-y-4 break-words rounded-xl border p-5">
    <div className="flex items-start gap-3">
      <span className="grid size-10 shrink-0 place-items-center rounded-lg bg-indigo-100 text-indigo-700 dark:bg-indigo-500/20 dark:text-indigo-200"><Icon aria-hidden className="size-5"/></span>
      <div className="min-w-0 flex-1 space-y-1">
        <h3 id={"resource-"+r.id} className="text-base font-semibold leading-snug">{link?
          <a href={link} target="_blank" rel="noopener noreferrer" className="underline-offset-4 hover:underline">{r.title}
            <ExternalLink aria-hidden className="ml-1.5 inline size-4 align-[-2px] text-muted-foreground"/><span className="sr-only"> (opens in a new tab)</span></a>:r.title}</h3>
        {provider && <p className="text-sm text-muted-foreground">{provider}{r.part && <>, part of {r.part}</>}</p>}
      </div>
    </div>
    <div className="flex flex-wrap gap-2">
      <Badge>{r.kind}</Badge>
      {r.concept && <Badge tone="Developing">{r.concept}</Badge>}
      {r.origin==="youtube"?<Badge tone="Weak">Found on YouTube, not reviewed</Badge>:r.origin==="curated"?<Badge tone="Strong">Curated</Badge>:null}
    </div>
    <dl className="flex flex-wrap gap-x-6 gap-y-2 text-sm">
      {group==="videos" && <div><dt className="flex items-center gap-1 text-muted-foreground"><Clock aria-hidden className="size-3.5"/>{r.kind==="Playlist"?"Playlist length":"Video length"}</dt>
        <dd className="font-medium">{r.seconds?runtime(r.seconds):"Not published"}</dd></div>}
      <div><dt className="flex items-center gap-1 text-muted-foreground"><Timer aria-hidden className="size-3.5"/>Suggested study time</dt><dd className="font-medium">{r.minutes} min</dd></div>
      <div><dt className="text-muted-foreground">Level</dt><dd className="font-medium">{r.level==="Unrated"?"Not rated":r.level}</dd></div>
      <div><dt className="text-muted-foreground">Language</dt><dd className="font-medium">{r.language==="Unknown"?"Not listed":r.language}</dd></div>
      <div><dt className="text-muted-foreground">Cost</dt><dd className="font-medium">{r.cost}</dd></div>
    </dl>
    {r.exercise && <p className="text-sm leading-relaxed">{r.exercise}</p>}
    <div className="space-y-2 rounded-lg bg-muted p-4 text-sm leading-relaxed">
      <h4 className="font-semibold">Why this resource</h4>
      {r.facts.length>1?<ul className="list-disc space-y-1 pl-5">{r.facts.map(f=><li key={f}>{f}</li>)}</ul>:<p>{r.facts[0]}</p>}
      {r.tip && <p className="border-t border-foreground/10 pt-2"><Sparkles aria-hidden className="mr-1.5 inline size-4 align-[-2px] text-indigo-600 dark:text-indigo-300"/><span className="font-semibold">AI explanation:</span> {r.tip}</p>}
    </div>
    <div className="flex flex-wrap items-center gap-2">
      {link && <Button asChild size="sm" className="bg-indigo-600 text-white hover:bg-indigo-700"><a href={link} target="_blank" rel="noopener noreferrer">{action}<ExternalLink aria-hidden/><span className="sr-only"> (opens in a new tab)</span></a></Button>}
      <Button size="sm" variant="outline" disabled={busy} aria-pressed={r.bookmarked} onClick={()=>update({bookmarked:!r.bookmarked})}>
        {r.bookmarked?<BookmarkCheck aria-hidden/>:<Bookmark aria-hidden/>}{r.bookmarked?"Remove bookmark":"Bookmark"}</Button>
      <Button size="sm" variant="outline" disabled={busy} aria-pressed={r.completed} onClick={()=>update({completed:!r.completed})}>
        {r.completed && <Check aria-hidden/>}{r.completed?"Completed":"Mark completed"}</Button>
    </div>
    <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
      <div role="group" aria-label={"Usefulness of "+r.title} className="flex items-center gap-1"><span className="mr-1 text-muted-foreground">Useful?</span>
        {[1,2,3,4,5].map(n=><button key={n} type="button" aria-label={"Rate "+n+" out of 5"} aria-pressed={r.rating===n} disabled={busy} onClick={()=>update({rating:n})}
          className="rounded p-1 focus-visible:outline-2 focus-visible:outline-indigo-500 disabled:opacity-50">
          <Star aria-hidden className={"size-5 "+(n<=(r.rating??0)?"fill-amber-400 text-amber-500":"text-muted-foreground")}/></button>)}
      </div>
      {r.checked && <p className="text-xs text-muted-foreground">Link and details checked {day(r.checked)}</p>}
    </div>
  </article>;
}

export function LearningResources({path,selection,close}:{
  path:string; selection:Selection; close:()=>void
}) {
  const dialog=useRef<HTMLDialogElement>(null);
  const [kind,setKind]=useState<Kind|"">("");
  const [pages,setPages]=useState<Results[]>([]);
  const [page,setPage]=useState(0);
  const [error,setError]=useState("");
  const [notice,setNotice]=useState("");
  const [busy,setBusy]=useState(false);
  const [explaining,setExplaining]=useState(false);
  const [retry,setRetry]=useState(0);
  const saved=selection==="saved";
  const [dark]=useState(()=>document.documentElement.classList.contains("dark"));
  const results=pages[page];
  const items=results?.items.filter(r=>!saved || !kind || kinds[r.kind]?.group===kind)??[];
  const counts=saved && results?Object.fromEntries(filters.slice(1).map(([k])=>[k,results.items.filter(r=>kinds[r.kind]?.group===k).length])) as Record<Kind,number>:results?.counts;
  const query=saved?"":kind;     // Saved items are filtered on this page, so a filter change does not reload them.
  const ask=useCallback((extra:object)=>api.post<Results>(path+"/resources",
    {...(selection==="saved"?{}:selection),...(query?{kind:query}:{}),...extra}),[path,selection,query]);
  useEffect(()=>{
    const node=dialog.current!;
    node.showModal();
    return ()=>node.close();
  },[]);
  useEffect(()=>{
    let active=true;
    setPages([]);setPage(0);setError("");setNotice("");
    async function load() {
      try {
        const data:Results=saved?{items:await api.get<Resource[]>("/career/resources/saved"),more:false}:await ask({});
        if(active) setPages([data]);
      } catch {
        if(active) setError("Could not load resources. Check your connection and try again.");
      }
    }
    void load();
    return ()=>{active=false};
  },[ask,saved,retry]);
  useEffect(()=>{dialog.current?.scrollTo({top:0})},[page,kind]);

  async function run(work:()=>Promise<void>,failure:string) {
    setBusy(true);setError("");setNotice("");
    try {
      await work();
    } catch(e) {
      setError(failure+(e instanceof Error && e.message?" "+message(e):""));
    } finally {
      setBusy(false);
    }
  }
  const patch=(changes:Map<number,Partial<Resource>>)=>setPages(old=>old.map(p=>({...p,items:p.items
    .map(r=>changes.has(r.id)?{...r,...changes.get(r.id)}:r).filter(r=>!saved || r.bookmarked)})));
  const update=(id:number,change:Partial<Progress>)=>run(async()=>{
    await api.patch("/career/resources/"+id,change);
    patch(new Map([[id,change]]));
  },"Could not save this change. Please try the action again.");
  const next=()=>page+1<pages.length?setPage(page+1):run(async()=>{
    // Send what was shown. A position would repeat or skip items after one is marked complete.
    const data=await ask({seen:pages.flatMap(p=>p.items.map(r=>r.id)).slice(-500)});
    setPages(old=>[...old,data]);
    setPage(page+1);
  },"Could not load more resources. Please try again.");
  async function explain() {
    setExplaining(true);
    await run(async()=>{
      const data=await ask({explain:results!.items.map(r=>r.id)});
      patch(new Map(data.items.map(r=>[r.id,{facts:r.facts,tip:r.tip}])));
      if(!data.explained) setNotice("The AI explanation is unavailable right now. The reasons listed on each card come straight from your records. Try again in about 15 minutes.");
    },"Could not explain these resources. Please try again.");
    setExplaining(false);
  }

  return <dialog ref={dialog} aria-labelledby="library-title" onCancel={close}
    // The page-level color tokens stay light in the dark theme, so this dialog applies the dark set itself.
    className={(dark?"dark ":"")+"m-auto w-[94vw] max-w-3xl max-h-[90dvh] rounded-2xl border border-border bg-background text-foreground backdrop:bg-black/55 shadow-xl"}>
    <header className="sticky top-0 z-10 space-y-3 border-b bg-background p-4">
      <div className="flex items-center justify-between gap-3">
        <h2 id="library-title" className="min-w-0 break-words text-xl font-semibold">{selection==="saved"?"Saved resources":selection.topic+" resources"}</h2>
        <Button variant="outline" onClick={close}>Close</Button>
      </div>
      <div role="group" aria-label="Filter by type" className="flex flex-wrap gap-2">{filters.map(([value,label])=>
        <Button key={label} size="sm" variant="outline" className={kind===value?"border-indigo-600 bg-indigo-600 text-white hover:bg-indigo-700 hover:text-white dark:border-indigo-600 dark:bg-indigo-600 dark:hover:bg-indigo-700":""} aria-pressed={kind===value} disabled={busy} onClick={()=>setKind(value)}>
          {label}{value && counts?" ("+counts[value]+")":""}</Button>)}</div>
    </header>
    <div className="space-y-4 p-4 text-sm">
      {error && <div role="alert" className="rounded-lg border border-red-400 p-3">{error} {!results && <Button size="sm" variant="outline" onClick={()=>setRetry(n=>n+1)}>Retry</Button>}</div>}
      {notice && <p role="status" className="rounded-lg border p-3">{notice}</p>}
      {!results && !error && <p role="status">Finding learning resources...</p>}
      {results && <>
        {!saved && <div className="space-y-2 leading-relaxed">
          {results.focus && <p><span className="font-semibold">Focus:</span> {results.focus}</p>}
          {results.activity && <p>{results.activity}</p>}
          <p className="text-muted-foreground">{results.discovery?"Curated items were checked by RecruitO. Items marked Found on YouTube came from a live search and were not reviewed."
            :"Live YouTube search is not set up, so every link here comes from the curated library."} Completing a resource does not change your task progress.</p>
          {results.ai && !!items.length && <div className="flex flex-wrap items-center gap-3"><Button size="sm" variant="outline" disabled={busy} onClick={()=>void explain()}><Sparkles aria-hidden/>{explaining?"Explaining...":"Explain with AI"}</Button>
            <span className="text-xs text-muted-foreground">Sends the reasons below, including your practice figures, to the AI provider.</span></div>}
        </div>}
        {!items.length && <p>{kind?"No items of this type here. Choose another filter.":saved?"Bookmark a resource from any session to see it here.":"No more matches available."}</p>}
        {items.map(r=><Card key={r.id} r={r} busy={busy} update={change=>void update(r.id,change)}/>)}
        <div className="flex flex-wrap justify-between gap-2">
          {page>0 && <Button disabled={busy} variant="outline" onClick={()=>setPage(page-1)}>Previous</Button>}
          {results.more && <Button disabled={busy} onClick={()=>void next()}>Show alternatives</Button>}
        </div>
      </>}
    </div>
  </dialog>;
}
