import { useEffect, useState } from "react";
import { api } from "../../lib/api";

export const panel = "rounded-2xl border border-white/10 bg-slate-900 p-4 md:p-5";
export const field = "min-w-0 rounded-xl border border-white/15 bg-slate-950 px-3 py-2.5 text-sm text-white focus:ring-2 focus:ring-violet-400";
export const button = "rounded-xl px-3 py-2 text-sm font-medium bg-violet-500/20 text-violet-100 hover:bg-violet-500/40 disabled:opacity-40";
export const message = (e: unknown) => e instanceof Error ? e.message : "Unable to complete the request.";

export function useAdmin<T>(path: string, interval = 0) {
  const [version, setVersion] = useState(0);
  const key = path + "#" + version;
  const [result, setResult] = useState<{ key: string; data?: T; error?: string }>();
  useEffect(() => {
    let current = true;
    let timer: number;
    const load = () => {
      api.get<T>("/admin/" + path).then(data => {
        if (current) setResult({key, data});
      }).catch(e => { if (current) setResult({key, error: message(e)}); })
        .finally(() => { if (current && interval > 0) timer = window.setTimeout(load, interval); });
    };
    timer = window.setTimeout(load, path.includes("search=") ? 220 : 0);
    return () => { current = false; window.clearTimeout(timer); };
  }, [key, path, interval]);
  const state = result?.key === key ? result : undefined;
  return { data: state?.data, error: state?.error, reload: () => setVersion(v => v+1) };
}
