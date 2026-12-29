import {useMemo,useState} from "react";
import {Button} from "@/components/ui/button";
import {api} from "../../../lib/api";
import {deadlinePassed,deadlineText} from "../../../lib/datetime";
import {LoadState,Skills,date,field,muted,panel,quiet,useFresh,type Facts} from "./shared";
import {EmptyState,Panel,Tag} from "../../../components/system";
import {button} from "../../../components/system/styles";

type Listing={id:number;title:string;company_name:string|null;location:string|null;type:string|null;experience:string|null;salary:string|null;skills:string[];vacancies:number;description:string|null;deadline:string|null;closes_at?:string|null;deadline_timezone?:string|null;posted_on:string;facts?:Facts};
/** Internal, international and similar words are not internships. */
export const isInternship=(j:Listing)=>j.facts?j.facts.employment==="internship":/\bintern(s|ships?)?\b/i.test(j.type?.trim()||j.title);

/** Every open listing, newest first. This view needs no personal data. */
export function Listings({internships,apply,version}:{internships:boolean;apply:(j:{id:number;title:string})=>void;version:number}) {
  const {data,error,reload}=useFresh(async()=>{const [jobs,mine]=await Promise.all([api.get<Listing[]>("/jobs"),api.get<{job_id:number}[]>("/applications").catch(()=>[])]);return {jobs,applied:new Set(mine.map(a=>a.job_id))}},"listings",version);
  const [search,setSearch]=useState(""),[place,setPlace]=useState(""),[note,setNotice]=useState("");
  const jobs=useMemo(()=>(data?.jobs??[]).filter(j=>!internships||isInternship(j)),[data,internships]);
  const places=useMemo(()=>[...new Set(jobs.map(j=>j.location).filter((l):l is string=>!!l&&l!=="Remote"))].sort(),[jobs]);
  const q=search.toLowerCase(),shown=jobs.filter(j=>(!q||[j.title,j.company_name??"",...j.skills].some(t=>t.toLowerCase().includes(q)))&&(!place||j.location===place||j.location==="Remote"));
  const detect=()=>{
    if(!navigator.geolocation) return setNotice("This browser cannot detect your location.");
    setNotice("Detecting your location…");
    navigator.geolocation.getCurrentPosition(async p=>{
      try {
        const r=await fetch(`https://nominatim.openstreetmap.org/reverse?format=json&lat=${p.coords.latitude}&lon=${p.coords.longitude}`);
        const a=((await r.json()) as {address?:{city?:string;town?:string;state?:string}}).address,city=a?.city??a?.town??a?.state;
        setNotice(city?`You are in ${city}.`:"Your location could not be detected.");
        if(city) setPlace(city);
      } catch {setNotice("Your location could not be detected.")}
    },()=>setNotice("Location access was denied."));
  };
  if(!data) return <LoadState error={error} loading={!error&&"Loading jobs…"} retry={reload}/>;
  return <div className="space-y-4"><section className={panel+" flex flex-wrap items-end gap-3"}><label className="min-w-56 flex-1 text-sm font-medium">Search listings<input className={field} value={search} onChange={e=>setSearch(e.target.value)} placeholder="Role, company or skill"/></label>
      <label className="text-sm font-medium">Location<select className={field} value={place} onChange={e=>setPlace(e.target.value)}><option value="">All locations</option><option value="Remote">Remote</option>{place&&place!=="Remote"&&!places.includes(place)&&<option>{place}</option>}{places.map(p=><option key={p}>{p}</option>)}</select></label>
      <Button variant="outline" className={quiet} onClick={detect}>Detect Location</Button>{note&&<p role="status" className={muted+" w-full"}>{note}</p>}</section>
    {!shown.length&&<EmptyState title={jobs.length?"No listing matches your search.":internships?"There are no internship listings right now.":"There are no job listings right now."}/>}
    {shown.length>0&&<Panel className="divide-y divide-line">{shown.map((j,i)=>{const ended=deadlinePassed(j.closes_at);return <article key={j.id} className="space-y-3 px-5 py-5"><div><h3 className="text-base font-semibold tracking-[-0.01em]">{j.title}</h3><p className="mt-0.5 text-sm text-soft">{j.company_name??"Company not stated"} · {j.location||"Location not stated"}</p>
      <p className="mt-1 text-sm">{[j.type||"Type not stated",j.salary||j.facts?.pay||"Pay not stated",j.experience,j.vacancies>0&&`${j.vacancies} opening${j.vacancies===1?"":"s"}`].filter(Boolean).join(" · ")}</p></div>
      {j.description&&<p className="line-clamp-2 max-w-[80ch] text-sm text-soft">{j.description}</p>}<Skills label="Skills" items={j.skills}/>
      <div className="flex flex-wrap items-center gap-3">{data.applied.has(j.id)?<Tag tone="good">Applied</Tag>:ended?<Tag tone="warn">Deadline passed</Tag>:<button type="button" className={i===0?button.primary:button.secondary} onClick={()=>apply(j)}>Apply Now</button>}
        <p className="text-xs text-soft sm:ml-auto">Posted {date(j.posted_on)}{j.deadline&&` · Apply by ${deadlineText(j.deadline,j.closes_at,j.deadline_timezone)}`}</p></div></article>})}</Panel>}</div>;
}
