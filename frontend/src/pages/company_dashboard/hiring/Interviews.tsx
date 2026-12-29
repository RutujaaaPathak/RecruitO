import {useState} from "react";
import {LoadState,Page,Tabs,useView} from "./shared";
import {InterviewList} from "../Interview";
import {Book,Optimizer,Rooms,Upcoming,useRounds,type Meeting} from "./Rounds";

const views=[["rounds","Interviews"],["book","Schedule one"],["plan","Plan several"],["rooms","Rooms"],["sessions","Sessions and calendars"]] as const;
export default function Interviews() {
  const {view,params,go}=useView(views.map(v=>v[0])),{data,error,busy,reload}=useRounds(),[edit,setEdit]=useState<Meeting>();
  const open=(v:typeof view)=>{setEdit(undefined);go({view:v,application:null})},done=()=>{setEdit(undefined);go({view:"rounds",application:null});void reload()};
  return <Page title="Interviews" need={["interviews"]} note="See who is coming, book interviews and plan several at once.">
    <Tabs items={views} view={view} go={open}/>
    {view==="sessions"?<InterviewList/>:!data?<LoadState error={error} loading={busy&&"Loading interviews"} retry={()=>void reload()}/>:
      view==="book"?<Book key={edit?.id??0} data={data} application={Number(params.get("application"))||0} edit={edit} done={done}/>:view==="plan"?<Optimizer data={data} done={done}/>:view==="rooms"?<Rooms data={data} reload={()=>void reload()}/>:<Upcoming data={data} reload={()=>void reload()} change={i=>{setEdit(i);go({view:"book"})}}/>}
  </Page>;
}
