export type Settings = {
  role:string; level:string; current:string[]; excluded:string[]; technologies:string[];
  companies:string[]; target:string; hours:number; days:number; format:string;
  language:string; cost:string; objective:string; ai:boolean; advanced:boolean;
};
export type Goal = Settings & {id:number; revision:number; archived:boolean};
export type Catalog = {roles:string[]; skills:string[]};
export type Profile = {
  resume:boolean;
  skills:Record<string,{claims:string[]; sources:string[]; status:string; suggestion:string}>;
  practice:Record<string,{count:number; average:number}>;
};
export type Task = {id:number; step:number; day:string; status:string; minutes:number; activity:string; carried:boolean};
export type Topic = {
  name:string; category:string; minutes:number; description:string; target:string; objective:string;
  difficulty:string; gap:string; prerequisites:string[]; demand:number; importance:number;
  reason:string; priority:number;
};
export type Analysis = {goal:Settings; topics:Topic[]; optional:string[]; profile:Profile; postings:number};
export type Version = {id:number; version:number; created:string; revision:number};
export type Plan = Omit<Analysis,"topics"> & {
  id:number; revision:number; version:number; topics:(Topic & {tasks:Task[]})[];
  timing:{start:string; finish:string; capacity:number; total:number; shortfall:number; remaining:number};
  coach:{ai:boolean; focus:string; advice:string; relevance:string; exercise:string; objective:string; project:string};
  progress:{completed:number; percent:number};
};

/** Server days have no time part, so read them as local days. */
export const local=(d:string)=>new Date(d+"T00:00:00");
export const short=(d:string)=>local(d).toLocaleDateString(undefined,{day:"numeric",month:"short"});
export const long=(d:string)=>local(d).toLocaleDateString(undefined,{day:"numeric",month:"short",year:"numeric"});
export const localToday=()=>new Date().toLocaleDateString("sv");
export const daysBetween=(from:string,to:string)=>Math.round((local(to).getTime()-local(from).getTime())/86400000);
export const count=(n:number,word:string)=>`${n} ${word}${n===1?"":"s"}`;
export const inHours=(minutes:number)=>Math.round(minutes/6)/10+" h";
