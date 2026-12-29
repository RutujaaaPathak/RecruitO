import { useEffect, useState } from "react";
import { api } from "../lib/api";

const root = "/interview-scheduling";
const days = ["Mon","Tue","Wed","Thu","Fri","Sat","Sun"];
const field = "block mt-1 w-full min-w-0 rounded-lg border border-slate-400/40 bg-white text-slate-900 p-2 dark:bg-slate-900 dark:text-white rc:border-line-strong rc:bg-surface rc:text-ink";
const btn = "rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white font-medium text-sm px-4 py-2 disabled:opacity-50 rc:bg-brand rc:hover:bg-brand-hover rc:text-on-brand";
const outline = "rounded-lg border border-indigo-400/60 px-3 py-2 text-sm disabled:opacity-50 rc:border-brand/30";
const panel = "my-4 rounded-2xl border border-indigo-400/30 p-4 text-sm space-y-3 rc:rounded-xl rc:border-line rc:bg-surface";
const localZone = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
const zones = (Intl as unknown as {supportedValuesOf?:(key:string)=>string[]}).supportedValuesOf?.("timeZone") ?? [];
const message = (e:unknown) => e instanceof Error ? e.message : "Unable to update schedule";
const dateText = (iso:string) => new Date(iso).toLocaleString(undefined,{dateStyle:"medium",timeStyle:"short"});
type Work = {day:number; start:string; end:string};
type Calendar = {id?:number; label:string; zone:string; preference:string; windows:Work[]; unavailable:string[];version:number};
type Meeting = {id:number; application_id:number; round_number:number; response:string; version:number; status:string;
  interview_preferences?:{duration:number; panel?:number[];buffer?:number}|null};
const fresh = (label="self"): Calendar => ({label,zone:localZone,preference:"any",version:0,unavailable:[],
  windows:days.slice(0,5).map((_,day)=>({day,start:"09:00",end:"17:00"}))});

export function Availability({company=false}:{company?:boolean}) {
  const [all,setAll]=useState<Calendar[]>([]);
  const [cal,setCal]=useState(fresh());
  const [busy,setBusy]=useState(true);
  const [notice,setNotice]=useState("");
  const [away,setAway]=useState("");
  useEffect(()=>{
    api.get<Calendar[]>(root+"/calendars").then(rows=>{
      setAll(rows);setCal(rows.find(x=>x.label==="self")??fresh());
    }).catch(e=>setNotice(message(e))).finally(()=>setBusy(false));
  },[]);
  async function save(){
    setBusy(true);setNotice("");
    try {
      const {label,zone,preference,windows,unavailable,version}=cal;
      const saved=await api.put<Calendar>(root+"/calendars",{label,zone,preference,windows,unavailable,version});
      setAll(old=>[...old.filter(c=>c.id!==saved.id),saved]);
      setCal(saved);setNotice("Saved. Existing bookings keep their confirmed times.");
    } catch(e){setNotice(message(e))} finally{setBusy(false)}
  }
  return <details className={panel+(company?"":" rc:my-0 rc:px-5 rc:shadow-panel")}>
    <summary className="cursor-pointer font-semibold">{company?"Interviewer calendars":"My availability"} · {all.length?"Saved":"Set working hours"}</summary>
    <p>Use local times. Add separate windows for split shifts. Remove all windows to pause new suggestions.</p>
    {company && <>
      <label className="block">Team member
        <select className={field} value={cal.label==="self"?"self":cal.id??"new"} disabled={busy}
          onChange={e=>{setNotice("");setCal(all.find(c=>String(c.id)===e.target.value || c.label===e.target.value)??fresh(e.target.value==="self"?"self":""))}}>
          <option value="self">Me</option>
          {all.filter(c=>c.label!=="self").map(c=><option key={c.id} value={c.id}>{c.label}</option>)}
          <option value="new">+ Add interviewer</option>
        </select>
      </label>
      {!cal.id && cal.label!=="self" && <label className="block">Interviewer name or team identifier
        <input className={field} maxLength={80} value={cal.label} onChange={e=>setCal({...cal,label:e.target.value})}/></label>}
    </>}
    <div className="grid gap-3 sm:grid-cols-2">
      <label>Time zone<input className={field} list="schedule-zones" value={cal.zone} onChange={e=>setCal({...cal,zone:e.target.value})}/></label>
      <datalist id="schedule-zones">{["UTC",...zones].map(z=><option key={z} value={z}/>)}</datalist>
      <label>Preferred start<select className={field} value={cal.preference} onChange={e=>setCal({...cal,preference:e.target.value})}>
        <option value="any">Any time</option><option value="morning">Before noon</option><option value="afternoon">Noon or later</option>
      </select></label>
    </div>
    {cal.windows.map((w,i)=>{
      const update=(part:Partial<Work>)=>setCal({...cal,windows:cal.windows.map((v,j)=>i===j?{...v,...part}:v)});
      return <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 items-end" key={i}>
        <label>Day<select className={field} value={w.day} onChange={e=>update({day:Number(e.target.value)})}>{days.map((d,j)=><option key={d} value={j}>{d}</option>)}</select></label>
        <label>Start<input type="time" className={field} value={w.start} onChange={e=>update({start:e.target.value})}/></label>
        <label>End<input type="time" className={field} value={w.end} onChange={e=>update({end:e.target.value})}/></label>
        <button className={outline} onClick={()=>setCal({...cal,windows:cal.windows.filter((_,j)=>i!==j)})}>Remove</button>
      </div>
    })}
    <button className={outline} onClick={()=>setCal({...cal,windows:[...cal.windows,{day:0,start:"09:00",end:"17:00"}]})}>+ Working window</button>
    <div className="flex flex-wrap gap-2 items-end">
      <label>Day off<input type="date" className={field} value={away} onChange={e=>setAway(e.target.value)}/></label>
      <button className={outline} disabled={!away} onClick={()=>{setCal({...cal,unavailable:[...new Set([...cal.unavailable,away])]});setAway("")}}>Add day off</button>
      {cal.unavailable.map(d=><button key={d} className={outline} onClick={()=>setCal({...cal,unavailable:cal.unavailable.filter(x=>x!==d)})}>{d} ×</button>)}
    </div>
    <button className={btn} disabled={busy||!cal.label.trim()} onClick={save}>{busy?"Loading…":"Save availability"}</button>
    <p role="status">{notice}</p>
  </details>
}

type Slot={start:string;end:string;score:number;parts:{overlap:number;preferences:number;waiting:number}};
export function Planner({application,meeting,done}:{application:number;meeting?:Meeting;done:()=>void}) {
  const [team,setTeam]=useState<Calendar[]>([]);
  const [ids,setIds]=useState<number[]>(meeting?.interview_preferences?.panel??[]);
  const [duration,setDuration]=useState(meeting?.interview_preferences?.duration??30);
  const [buffer,setBuffer]=useState(meeting?.interview_preferences?.buffer??0);
  const [round,setRound]=useState(meeting?.round_number??1);
  const [after,setAfter]=useState("");
  const [range,setRange]=useState(14);
  const [notice,setNotice]=useState("");
  const [busy,setBusy]=useState(false);
  const [result,setResult]=useState<{plan:object; slots:Slot[];total:number;key:string}>();
  const [choice,setChoice]=useState("");
  function reset(){setResult(undefined);setChoice("");setNotice("")}
  async function load(){
    reset();
    try{setTeam(await api.get<Calendar[]>(root+"/calendars"))}catch(e){setNotice(message(e))}
  }
  async function search(){
    reset();setBusy(true);
    try{
      const from=after?new Date(after):new Date();
      const plan={application_id:application,round_number:round,interview_id:meeting?.id,version:meeting?.version??0,
        panel:ids,duration,buffer,after:from.toISOString(),before:new Date(+from+range*86400000).toISOString()};
      const data=await api.post<{slots:Slot[];total:number}>(root+"/suggest",plan);
      setResult({...data,plan,key:crypto.randomUUID()});
    }catch(e){setNotice(message(e))}finally{setBusy(false)}
  }
  async function confirm(){
    if(!result||!choice)return;
    setBusy(true);
    try{
      await api.post(root+"/confirm",{...result.plan,start:choice,key:result.key});
      reset();setNotice("Booked. The candidate has been notified in RecruitO.");done();
    }catch(e){setNotice(message(e))}finally{setBusy(false)}
  }
  return <details className={panel} onToggle={e=>{if(e.currentTarget.open)void load()}}>
    <summary className="cursor-pointer font-semibold">{meeting?"Change time or panel":"Find an interview time"}</summary>
    <p>Save interviewer calendars under Interviews. Candidates set their own availability there too. Complete earlier rounds before booking the next.</p>
    <fieldset disabled={busy} onChange={reset} className="space-y-3">
      <legend className="font-semibold">Required interviewers</legend>
      <div className="flex flex-wrap gap-3">
        {team.map(c=><label key={c.id}><input type="checkbox" checked={ids.includes(c.id!)}
          onChange={e=>setIds(e.target.checked?[...ids,c.id!]:ids.filter(v=>v!==c.id))}/> {c.label==="self"?"Me":c.label}</label>)}
        {!team.length && <span>No calendars loaded.</span>}
      </div>
      <div className="grid grid-cols-2 gap-2">
        <label>Round<input className={field} type="number" min={1} max={20} disabled={!!meeting} value={round} onChange={e=>setRound(+e.target.value)}/></label>
        <label>Duration (min)<input className={field} type="number" min={5} max={480} value={duration} onChange={e=>setDuration(+e.target.value)}/></label>
        <label>Buffer each side (min)<input className={field} type="number" min={0} max={120} value={buffer} onChange={e=>setBuffer(+e.target.value)}/></label>
        <label>Search days<input className={field} type="number" min={1} max={31} value={range} onChange={e=>setRange(+e.target.value)}/></label>
      </div>
      <label className="block">Earliest start · {localZone} (blank starts now)
        <input className={field} type="datetime-local" value={after} onChange={e=>setAfter(e.target.value)}/></label>
    </fieldset>
    <button className={btn} disabled={busy||!ids.length} onClick={search}>{busy?"Working…":"Rank available times"}</button>
    {result && <>
      <p>{result.total} matching slots · {localZone}. Up to 30 points for shared free time, 40 for preferences and 30 for shorter waits.</p>
      <div className="max-h-64 overflow-auto space-y-2">
        {result.slots.map(s=><label key={s.start} className="block rounded-lg border border-indigo-400/40 p-3 cursor-pointer rc:border-brand/30">
          <input type="radio" disabled={busy} checked={choice===s.start} onChange={()=>setChoice(s.start)}/> {dateText(s.start)} – {new Date(s.end).toLocaleTimeString([], {hour:"2-digit",minute:"2-digit",timeZoneName:"short"})}
          <div className="text-xs mt-1">{s.score}/100 · Overlap {s.parts.overlap} · Preferences {s.parts.preferences} · Wait {s.parts.waiting}</div>
        </label>)}
      </div>
      <button disabled={busy||!choice} onClick={confirm} className={btn}>Confirm selected time</button>
    </>}
    <p role="status">{notice}</p>
  </details>
}

type EventRow={action:string;at:string;start:string|null;duration:number;panel?:number[];actor?:number};
export function ScheduleActions({meeting,refresh,candidate=false}:{meeting:Meeting;refresh:()=>void;candidate?:boolean}) {
  const [events,setEvents]=useState<EventRow[]>([]);
  const [notice,setNotice]=useState("");
  const [busy,setBusy]=useState(false);
  async function history(){
    setNotice("");
    try{setEvents(await api.get<EventRow[]>(root+"/"+meeting.id+"/history"))}catch(e){setNotice(message(e))}
  }
  async function respond(action:string){
    if(action==="decline"&&!window.confirm("Decline and release this interview time?"))return;
    setBusy(true);
    try{
      await api.post(root+"/"+meeting.id+"/response",{action,version:meeting.version,
        key:["response",meeting.id,meeting.version,action].join("-")});
      setNotice("Response saved.");refresh();
    }catch(e){setNotice(message(e))}finally{setBusy(false)}
  }
  return <div className="text-sm space-y-2 mt-3">
    <p>Round {meeting.round_number} · {meeting.response}</p>
    {candidate && meeting.status==="scheduled" && <div className="flex flex-wrap gap-2">
      {meeting.response!=="accepted" && <button disabled={busy} className={btn} onClick={()=>respond("accept")}>Accept</button>}
      {meeting.response!=="reschedule requested" && <button disabled={busy} className={outline} onClick={()=>respond("request_reschedule")}>Request rescheduling</button>}
      <button disabled={busy} className={outline} onClick={()=>respond("decline")}>Decline</button>
    </div>}
    {meeting.response==="reschedule requested" && meeting.status==="scheduled" && <p>The original slot stays reserved until changed or cancelled.</p>}
    <details onToggle={e=>{if(e.currentTarget.open)void history()}}>
      <summary className="cursor-pointer">Scheduling history</summary>
      {events.length===0 && <p>No recorded changes yet.</p>}
      {events.map((v,i)=><div key={i} className="border-l border-indigo-400 pl-2 my-2 rc:border-brand">
        {dateText(v.at)} · {v.action.split("_").join(" ")}
        {v.start && <p>{dateText(v.start)} · {v.duration} min</p>}
        {v.panel?.length ? <p>Panel IDs {v.panel.join(", ")}</p>:null}
      </div>)}
    </details>
    <p role="status">{notice}</p>
  </div>
}
