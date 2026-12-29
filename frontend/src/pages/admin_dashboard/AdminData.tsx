import type { ReactNode } from "react";
import { Notice, Placeholder } from "../../components/system";
import { Modal } from "../../components/system/Modal";
import { button } from "../../components/system/styles";

export function RequestState({error, reload}: {error?: string; reload: () => void}) {
  return error ? <Notice tone="bad">{error} <button type="button" className="rc-focus rounded font-medium underline underline-offset-4" onClick={reload}>Retry</button></Notice>
    : <div role="status"><span className="sr-only">Loading records...</span><Placeholder className="h-64" /></div>;
}

/** Asks before an administrator changes something for other people. */
export function Ask({title, children, confirm, danger, close, run}: {title:string; children?:ReactNode; confirm:string; danger?:boolean; close:()=>void; run:()=>void}) {
  return <Modal size="sm" title={title} onClose={close} footer={<>
    <button type="button" className={button.secondary} onClick={close}>Cancel</button>
    <button type="button" className={danger ? button.danger : button.primary} onClick={run}>{confirm}</button>
  </>}>{children && <div className="text-sm text-soft">{children}</div>}</Modal>;
}
