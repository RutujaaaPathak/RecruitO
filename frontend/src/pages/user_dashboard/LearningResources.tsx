import {useEffect,useRef,useState} from "react";
import {button} from "../../components/system/styles";
import {ResourceList,type Selection} from "./resources/ResourceList";

export type {Selection};

/** The pop-up that other pages open for one topic. The full page is resources/ResourcesPage. */
export function LearningResources({path,selection,close}:{path:string;selection:Selection;close:()=>void}) {
  const dialog=useRef<HTMLDialogElement>(null);
  const [dark]=useState(()=>document.documentElement.classList.contains("dark"));
  useEffect(()=>{
    const node=dialog.current!;
    node.showModal();
    return ()=>node.close();
  },[]);
  return <dialog ref={dialog} aria-labelledby="library-title" onCancel={close}
    // The page-level color tokens stay light in the dark theme, so this dialog applies the dark set itself.
    className={(dark?"dark ":"")+"m-auto max-h-[90dvh] w-[94vw] max-w-3xl rounded-xl border border-line bg-surface text-ink [overflow-wrap:anywhere] backdrop:bg-black/55"}>
    <header className="sticky top-0 z-10 flex items-center justify-between gap-3 border-b border-line bg-surface px-5 py-3">
      <h2 id="library-title" className="min-w-0 text-lg font-semibold">{selection==="saved"?"Saved resources":selection.topic+" resources"}</h2>
      <button type="button" className={button.secondary} onClick={close}>Close</button>
    </header>
    <ResourceList path={path} selection={selection}/>
  </dialog>;
}
