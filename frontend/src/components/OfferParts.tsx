import {Badge,Button,inset,muted} from "../pages/company_dashboard/hiring/shared";
import {Fragment} from "react";
export type OfferView={id:number;application:number;status:string;current:number|null;expires:string|null;job:{id:number;title:string};company:string;notice:string;
  versions:{number:number;terms:[string,string][];created:string;issued:string|null;changes:{label:string;before:string;after:string}[]}[];history:{action:string;note:string;at:string;version:number|null;by:string}[]};
const time=(iso:string)=>new Date(iso).toLocaleString(undefined,{dateStyle:"medium",timeStyle:"short"});
/** The terms of the newest version, what changed since the one before, and earlier versions. Used by both sides. */
export function OfferTerms({o,files}:{o:OfferView;files:(version:number,kind:"pdf"|"docx")=>void}) {
  const [now,...old]=[...o.versions].reverse();
  if(!now) return null;
  const table=(v:OfferView["versions"][number])=><dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-[12rem_1fr]">{v.terms.map(([k,t])=><Fragment key={k}><dt className={muted}>{k}</dt><dd className="whitespace-pre-wrap">{t}</dd></Fragment>)}</dl>;
  const links=(v:number)=><div className="flex gap-2"><Button size="sm" variant="outline" onClick={()=>files(v,"pdf")}>PDF</Button><Button size="sm" variant="outline" onClick={()=>files(v,"docx")}>Word</Button></div>;
  return <div className="space-y-4"><div className="flex flex-wrap items-center justify-between gap-2"><p className="font-medium">Version {now.number}{now.issued?` · sent ${time(now.issued)}`:" · not sent"}{o.status==="issued"&&o.expires&&` · open until ${time(o.expires)}`}</p>{links(now.number)}</div>{table(now)}
    {now.changes.length>0&&<div className={inset+" !p-3 text-sm"}><p className="font-medium">Changed since the version before</p><ul className="list-disc pl-5">{now.changes.map(c=><li key={c.label}>{c.label}: {c.before} → {c.after}</li>)}</ul></div>}
    {old.map(v=><details key={v.number}><summary className="cursor-pointer text-sm font-medium">Version {v.number}</summary><div className="mt-2 space-y-2">{table(v)}{links(v.number)}</div></details>)}<p className={muted}>{o.notice}</p></div>;
}
export function OfferHistory({o}:{o:OfferView}) {
  return <section className="space-y-2 border-t border-line pt-4 text-sm"><h3 className="font-semibold">Conversation and history</h3><ol className="space-y-2">{o.history.map((h,n)=><li key={n} className="border-l-2 border-indigo-400 pl-3 rc:border-brand">{time(h.at)} · {h.by} · <Badge>{h.action}</Badge>{h.version!==null&&` version ${h.version}`}{h.note&&<p className="whitespace-pre-wrap">{h.note}</p>}</li>)}</ol></section>;
}
