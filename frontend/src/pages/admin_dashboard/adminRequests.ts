import { useEffect, useState } from "react";
import { api } from "../../lib/api";
import { parseApiDate, type ApiDate } from "../../lib/datetime";
import { button as buttons, control, heading, panel as frame } from "../../components/system/styles";

export const panel = frame + " p-5";
export { control as field, heading };
export const button = buttons.secondary;
export const primary = buttons.primary;
/** What an action answered. */
export type Note = { tone: "good" | "bad"; text: string };
/** A server time in the reader's own time zone. The server sends UTC. */
export const when = (value: ApiDate) => parseApiDate(value)?.toLocaleString(undefined, { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" }) ?? "Not known";
export const failure = (e: unknown): Note => ({ tone: "bad", text: message(e) });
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
