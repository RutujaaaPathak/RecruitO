import { useEffect, useState } from "react";
import { api } from "../lib/api";

export type CandidatePreferences = {
  dark_mode: boolean; job_alerts: boolean; email_notifications: boolean; share_profile: boolean;
};
export type CompanyPreferences = {
  duration: number; max_warnings: number; auto_terminate: boolean; min_score: number;
  mode: string; stages: string[]; email_new_applicants: boolean; email_flagged: boolean;
};
export type AccountSettings<T> = {preferences: T; two_factor: boolean; recovery_remaining: number};

export function usePreferences<T>() {
  const [data,setData] = useState<AccountSettings<T>>();
  const [error,setError] = useState("");
  const [notice,setNotice] = useState("");
  const [busy,setBusy] = useState(false);
  const [version,retry] = useState(0);
  useEffect(() => {
    let live = true;
    api.get<AccountSettings<T>>("/settings").then(res => {
      if (live) {setData(res); setError("");}
    }).catch(e => {if (live) setError(e.message);});
    return () => {live=false;};
  },[version]);
  function update(change:Partial<T>) {
    setNotice("");
    setData(old=>old && {...old,preferences:{...old.preferences,...change}});
  }
  async function save() {
    if (!data || busy) return;
    setBusy(true);
    setNotice("");
    setError("");
    try {
      const result=await api.put<AccountSettings<T>>("/settings",data.preferences);
      setData(result);
      setNotice("Preferences saved.");
      return result.preferences;
    } catch(e) {setError(e instanceof Error? e.message:"Unable to save preferences.");}
    finally {setBusy(false);}
  }
  return {data,error,notice,busy,save,update,reload:()=>retry(v=>v+1)};
}
