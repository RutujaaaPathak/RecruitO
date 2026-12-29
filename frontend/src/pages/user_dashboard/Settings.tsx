import { useEffect } from "react";
import { Notice, PageHeader, Panel, PanelHeader } from "../../components/system";
import { button } from "../../components/system/styles";
import TwoFactor from "../../components/TwoFactor";
import { usePreferences, type CandidatePreferences } from "../../lib/usePreferences";
import { applyTheme, THEME_EVENT } from "../../lib/theme";

const options = [
  ["dark_mode", "Dark mode", "Use dark colors in your dashboard."],
  ["job_alerts", "Job alerts", "Get an in-app alert when a new listing matches a skill on your profile."],
  ["email_notifications", "Email notifications", "Send application and interview updates by email, plus matching job alerts when enabled."],
  ["share_profile", "Share profile details", "Share contact information, skills and resume insights with employers you apply to. Your name and application remain visible."]
] as const;

export default function Settings() {
  const {data,error,notice,busy,update,save,reload}=usePreferences<CandidatePreferences>();
  useEffect(()=>{
    const follow=(e:Event)=>update({dark_mode:(e as CustomEvent<boolean>).detail});
    window.addEventListener(THEME_EVENT,follow);
    return ()=>window.removeEventListener(THEME_EVENT,follow);
  });
  if (!data) return error?<Notice tone="bad">{error} <button type="button" className="rc-focus rounded font-medium underline underline-offset-4" onClick={reload}>Retry</button></Notice>:<p>Loading settings...</p>;
  return <div className="max-w-5xl space-y-6 text-ink">
    <PageHeader title="Settings" text="How RecruitO looks, what it tells you, and how your account is protected."/>
    <Panel aria-labelledby="preferences"><PanelHeader id="preferences" title="Preferences"/><div className="divide-y divide-line">
      {options.map(([key,title,description])=>
        <label key={key} className="flex cursor-pointer items-center justify-between gap-6 px-5 py-4 text-[15px] font-medium">
          <span>{title}<span className="mt-0.5 block text-sm font-normal text-soft">{description}</span></span>
          <input type="checkbox" role="switch" aria-label={title} checked={data.preferences[key]} disabled={busy}
            className="accent-brand w-5 h-5 shrink-0" onChange={e=>update({[key]:e.target.checked})}/>
        </label>)}</div>
      <div className="space-y-3 border-t border-line px-5 py-4"><button type="button" disabled={busy} className={button.primary} onClick={async()=>{
        const saved=await save();
        if (saved) applyTheme(saved.dark_mode);
      }}>{busy?"Saving...":"Save preferences"}</button>
      {notice && <Notice tone="good">{notice}</Notice>}
      {error && <Notice tone="bad">{error}</Notice>}</div>
    </Panel>
    <TwoFactor enabled={data.two_factor} remaining={data.recovery_remaining}/>
  </div>;
}
