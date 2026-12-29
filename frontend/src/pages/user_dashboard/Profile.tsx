import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Pencil } from "lucide-react";
import SkillVerification from "../../components/SkillVerification";
import { ButtonLink, Initials, Notice, PageHeader, Panel, PanelHeader, Placeholder } from "../../components/system";
import { ConfirmDelete } from "../../components/system/Modal";
import { button, chip, field, label } from "../../components/system/styles";
import { apiDate } from "@/lib/datetime";
import { api } from "../../lib/api";

interface ProfileData {
  id: number;
  name: string;
  email: string;
  phone: string | null;
  category: string | null;
  skills: string[] | null;
}

interface ResumeData {
  id: number;
  original_filename: string;
  uploaded_at: string;
}

const said = (e: unknown, otherwise: string) => e instanceof Error ? e.message : otherwise;
const list = (text: string) => text.split(",").map(s => s.trim()).filter(Boolean);

export default function Profile() {
  const [profile, setProfile] = useState<ProfileData>();
  // `undefined` means that it could not be loaded. `null` means that there is none.
  const [resume, setResume] = useState<ResumeData | null>();
  const [error, setError] = useState("");
  const [done, setDone] = useState("");
  const [editing, setEditing] = useState(false);
  const [removing, setRemoving] = useState<"ask" | "busy">();

  const load = useCallback(async () => {
    setError("");
    try {
      const [person, file] = await Promise.all([api.get<ProfileData>("/profile"),
        api.get<ResumeData>("/resume").catch(e => (e as { status?: number }).status === 404 ? null : undefined)]);
      setProfile(person);
      setResume(file);
    } catch (e) {
      setError(said(e, "Failed to load profile"));
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const remove = async () => {
    setRemoving("busy");
    setError("");
    setDone("");
    try {
      await api.del("/resume");
      await load();
      setDone("Resume removed.");
    } catch (e) {
      setError(said(e, "Failed to remove resume"));
    } finally {
      setRemoving(undefined);
    }
  };

  return <div className="max-w-5xl space-y-6 text-ink [overflow-wrap:anywhere]">
    <PageHeader title="Profile" text="Your details and skills. RecruitO uses them to find jobs that fit you.">
      {profile && !editing && <button type="button" className={button.primary} onClick={() => { setDone(""); setEditing(true); }}><Pencil size={15} aria-hidden />Edit Profile</button>}
    </PageHeader>
    {error && <Notice tone="bad">{error}{!profile && <> <button type="button" className="rc-focus rounded font-medium underline underline-offset-4" onClick={load}>Try again</button></>}</Notice>}
    {done && <Notice tone="good" onDismiss={() => setDone("")}>{done}</Notice>}
    {!profile && !error && <><p role="status" className="sr-only">Loading profile...</p><Placeholder className="h-72" /></>}
    {profile && <>
      {editing ? <Edit profile={profile} cancel={() => setEditing(false)} saved={p => { setProfile(p); setEditing(false); setDone("Profile updated."); }} /> : <View profile={profile} />}
      <Panel aria-labelledby="resume">
        <PanelHeader id="resume" title="Resume" />
        <div className="flex flex-wrap items-center justify-between gap-4 px-5 pb-5 pt-1">
          {resume ? <div className="text-sm"><p className="font-medium">{resume.original_filename}</p><p className="mt-0.5 text-soft">Uploaded {apiDate(resume.uploaded_at).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}</p></div>
            : <p className="text-sm text-soft">{resume === null ? "No resume uploaded yet. With one, RecruitO can compare you with each job." : "Your resume could not be loaded."}</p>}
          <div className="flex flex-wrap gap-2"><ButtonLink to="/dashboard/resume">{resume === null ? "Add a resume" : "Open Resume"}</ButtonLink>
            {resume && <button type="button" className={button.dangerOutline} onClick={() => setRemoving("ask")}>Remove Resume</button>}</div>
        </div>
      </Panel>
      <SkillVerification key={JSON.stringify([profile.id, profile.skills, resume?.uploaded_at])} />
    </>}
    {removing && resume && <ConfirmDelete title="Remove this resume?" confirm="Remove resume" working="Removing..." busy={removing === "busy"} onClose={() => setRemoving(undefined)} onConfirm={() => void remove()}>
      <p>{resume.original_filename} is deleted from your account. Applications you already sent keep their own copy.</p></ConfirmDelete>}
  </div>;
}

function View({ profile }: { profile: ProfileData }) {
  const facts: [string, ReactNode][] = [["Email", profile.email], ["Phone", profile.phone], ["Career category", profile.category]];
  return <Panel aria-label="Your details">
    <div className="flex items-center gap-4 px-5 pt-5"><Initials name={profile.name} className="size-14 text-lg" /><h2 className="text-xl font-semibold tracking-[-0.015em]">{profile.name || "Your Name"}</h2></div>
    <dl className="grid gap-x-8 gap-y-4 px-5 py-5 text-sm sm:grid-cols-3">{facts.map(([name, value]) => <div key={name}><dt className="text-soft">{name}</dt><dd className="mt-1 font-medium">{value || <span className="font-normal text-warn">Not added</span>}</dd></div>)}</dl>
    <div className="border-t border-line px-5 py-4 text-sm"><h3 className="text-sm font-normal tracking-normal text-soft">Skills</h3>
      {profile.skills?.length ? <ul className="mt-2 flex flex-wrap gap-2">{profile.skills.map(s => <li key={s} className={chip + " !text-sm !text-ink"}>{s}</li>)}</ul> : <p className="mt-1 text-warn">Not added</p>}</div>
  </Panel>;
}

function Edit({ profile, cancel, saved }: { profile: ProfileData; cancel: () => void; saved: (p: ProfileData) => void }) {
  const [form, setForm] = useState({ name: profile.name, phone: profile.phone ?? "", category: profile.category ?? "", skills: (profile.skills ?? []).join(", ") });
  const [busy, setBusy] = useState(false), [error, setError] = useState("");
  const set = (key: keyof typeof form) => (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value });
  const save = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const skills = list(form.skills);
      saved(await api.put<ProfileData>("/profile", { name: form.name, phone: form.phone || null, category: form.category || null, skills: skills.length ? skills : null }));
    } catch (x) {
      setError(said(x, "Failed to save profile"));
      setBusy(false);
    }
  };
  return <Panel aria-labelledby="edit"><PanelHeader id="edit" title="Edit your details" />
    <form onSubmit={save} className="space-y-5 px-5 pb-5 pt-3">
      <div className="grid gap-5 sm:grid-cols-2">
        <label><span className={label}>Full Name</span><input className={field} required value={form.name} onChange={set("name")} /></label>
        <label><span className={label}>Email Address</span><input className={field} disabled value={profile.email} /></label>
        <label><span className={label}>Phone</span><input className={field} type="tel" value={form.phone} onChange={set("phone")} /></label>
        <label><span className={label}>Career category</span><input className={field} value={form.category} onChange={set("category")} placeholder="For example Web Development" /></label>
      </div>
      <label className="block"><span className={label}>Skills, separated by commas</span><textarea className={field} rows={3} value={form.skills} onChange={set("skills")} placeholder="For example React, TypeScript, Node.js" /></label>
      {error && <Notice tone="bad">{error}</Notice>}
      <div className="flex flex-wrap gap-2"><button className={button.primary} disabled={busy}>{busy ? "Saving..." : "Save Changes"}</button><button type="button" className={button.secondary} disabled={busy} onClick={cancel}>Cancel</button></div>
    </form></Panel>;
}
