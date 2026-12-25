import { button } from "./adminRequests";

export function RequestState({error, reload}: {error?: string; reload: () => void}) {
  return error ? <div role="alert" className="p-4 text-rose-200">{error} <button className={button} onClick={reload}>Retry</button></div>
    : <p role="status" className="p-4 text-slate-400 animate-pulse">Loading records...</p>;
}
