import TwoFactor from "../../components/TwoFactor";
import { usePreferences, type CandidatePreferences } from "../../lib/usePreferences";

const options = [
  ["dark_mode", "Dark mode", "Use dark styling on dashboard navigation and theme-aware screens."],
  ["job_alerts", "Job alerts", "Get an in-app alert when a new listing matches a skill on your profile."],
  ["email_notifications", "Email notifications", "Send application and interview updates by email, plus matching job alerts when enabled."],
  ["share_profile", "Share profile details", "Share contact information, skills and resume insights with employers you apply to. Your name and application remain visible."]
] as const;

export default function Settings() {
  const {data,error,notice,busy,update,save,reload}=usePreferences<CandidatePreferences>();
  if (!data) return error?<button onClick={reload}>{error} Retry</button>:<p>Loading settings...</p>;
  return <div className="max-w-4xl space-y-6">
    <h1 className="text-3xl font-semibold">Settings</h1>
    <section className="rounded-2xl bg-white/5 border border-white/10 p-5 space-y-5">
      {options.map(([key,title,description])=>
        <label key={key} className="flex gap-4 items-start justify-between cursor-pointer">
          <span>{title}<span className="block text-sm text-slate-300 mt-1">{description}</span></span>
          <input type="checkbox" role="switch" aria-label={title} checked={data.preferences[key]} disabled={busy}
            className="accent-violet-500 w-5 h-5 shrink-0" onChange={e=>update({[key]:e.target.checked})}/>
        </label>)}
      <button disabled={busy} className="bg-violet-600 px-4 py-3 rounded-xl" onClick={async()=>{
        const saved=await save();
        if (saved) document.documentElement.classList.toggle("dark",saved.dark_mode);
      }}>{busy?"Saving...":"Save preferences"}</button>
      {notice && <p role="status">{notice}</p>}
      {error && <p role="alert" className="text-rose-300">{error}</p>}
    </section>
    <TwoFactor enabled={data.two_factor} remaining={data.recovery_remaining}/>
  </div>;
}
