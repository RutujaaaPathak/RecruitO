import {ExternalLink} from "lucide-react";
import {button} from "../../../components/system/styles";
import {hget,useLoad} from "../../company_dashboard/hiring/shared";
type Round={id:number;round:number;label:string;mode:string|null;link:string|null;venue:string|null;instructions:string;timezone:string|null;panel:string[];cancel_reason:string|null;attendance:string|null};
/** Interviews booked before panels have no such details, and the page then shows what it always did. */
export const useRoundDetails=()=>useLoad(()=>hget<Round[]>("/me/interviews"),"rounds");
/** `join` shows the meeting link as a button. It stands out once the time is accepted. */
export function RoundDetails({round:r,join,ready}:{round?:Round;join?:boolean;ready?:boolean}) {
  if(!r) return null;
  const where=r.mode==="online"?"Online":r.mode==="onsite"?"On site":r.mode==="phone"?"By phone":"";
  return <div className="mt-1 space-y-1 text-sm text-soft"><p>{[`Round ${r.round}`,r.label,where,r.venue].filter(Boolean).join(" · ")}</p>{r.panel.length>0&&<p>With {r.panel.join(", ")}</p>}{r.instructions&&<p className="whitespace-pre-wrap">{r.instructions}</p>}{r.cancel_reason&&<p>{r.cancel_reason}</p>}{r.link&&join&&<p className="pt-2"><a className={ready?button.primary:button.secondary} href={r.link} target="_blank" rel="noreferrer">Open meeting link<ExternalLink size={15} aria-hidden/></a></p>}</div>;
}
