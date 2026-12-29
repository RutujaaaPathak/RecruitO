import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Pencil } from "lucide-react";
import CompanyLayout from "./CompanyLayout";
import { useAccess } from "./hiring/shared";
import { api } from "../../lib/api";
import { Facts, Initials, Notice, PageHeader, Panel, PanelHeader, Placeholder, Tag } from "../../components/system";
import { button, field, label } from "../../components/system/styles";

interface CompanyData {
  id: number;
  name: string;
  website: string | null;
  registration_number: string | null;
  industry: string | null;
  location: string | null;
  size: string | null;
  about: string | null;
  approved?: boolean;
}

const said = (e: unknown, otherwise: string) => e instanceof Error ? e.message : otherwise;
const names = { industry: "Industry", size: "Company Size", location: "Location", website: "Website", registration_number: "Registration Number" } as const;
type Key = keyof typeof names;
const keys = Object.keys(names) as Key[];

export default function CompanyProfile(): JSX.Element {
  const { can } = useAccess();
  const [company, setCompany] = useState<CompanyData>();
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);
  const [editing, setEditing] = useState(false);

  const load = useCallback(() => {
    setError("");
    api.get<CompanyData>("/companies/me").then(setCompany).catch((e) => setError(said(e, "Failed to load company profile")));
  }, []);
  useEffect(load, [load]);

  const missing = <span className="font-normal text-warn">Not added</span>;
  const website = company?.website, link = website && /^https?:\/\//i.test(website) ? website : undefined;
  return (
    <CompanyLayout>
      <div className="mx-auto max-w-7xl"><div className="max-w-5xl space-y-6">
        <PageHeader title="Company Profile" text="What candidates and administrators see about your company.">
          {company && !editing && can("company") && <button type="button" className={button.primary} onClick={() => { setDone(false); setEditing(true); }}><Pencil size={15} aria-hidden />Edit profile</button>}
        </PageHeader>
        {error && <Notice tone="bad">{error} <button type="button" className="rc-focus rounded font-medium underline underline-offset-4" onClick={load}>Try again</button></Notice>}
        {done && <Notice tone="good" onDismiss={() => setDone(false)}>Company profile updated successfully</Notice>}
        {!company && !error && <div role="status"><span className="sr-only">Loading company profile...</span><Placeholder className="h-72" /></div>}
        {company && (editing ? <Edit company={company} cancel={() => setEditing(false)} saved={(c) => { setCompany({ ...company, ...c }); setEditing(false); setDone(true); }} />
          : <Panel aria-label="Company details">
            <div className="flex flex-wrap items-center gap-4 p-5">
              <Initials name={company.name} className="size-14 rounded-xl text-lg" />
              <h2 className="min-w-0 flex-1 text-xl font-semibold tracking-[-0.015em] [overflow-wrap:anywhere]">{company.name || "Your Company"}</h2>
              <Tag tone={company.approved === false ? "warn" : "good"}>{company.approved === false ? "Pending admin approval" : "Approved"}</Tag>
            </div>
            <Facts className="px-5 pb-5" items={keys.map((k) => [names[k], k === "website" && link ? <a href={link} target="_blank" rel="noreferrer" className="rc-focus rounded text-brand-ink underline-offset-4 hover:underline">{website}</a> : company[k] || missing])} />
            <div className="border-t border-line p-5 text-sm"><h3 className="text-sm font-normal tracking-normal text-faint">About Company</h3><p className="mt-1.5 max-w-[75ch] whitespace-pre-wrap leading-relaxed [overflow-wrap:anywhere]">{company.about || missing}</p></div>
          </Panel>)}
      </div></div>
    </CompanyLayout>
  );
}

function Edit({ company, cancel, saved }: { company: CompanyData; cancel: () => void; saved: (c: Partial<CompanyData>) => void }) {
  const [form, setForm] = useState({ name: company.name, about: company.about ?? "", ...Object.fromEntries(keys.map((k) => [k, company[k] ?? ""])) as Record<Key, string> });
  const [busy, setBusy] = useState(false), [error, setError] = useState("");
  const set = (key: keyof typeof form) => (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value });
  const save = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    const body = { name: form.name, about: form.about || null, ...Object.fromEntries(keys.map((k) => [k, form[k] || null])) };
    try {
      await api.put(`/companies/${company.id}`, body);
      saved(body);
    } catch (x) {
      setError(said(x, "Failed to save company profile"));
      setBusy(false);
    }
  };
  return <Panel aria-labelledby="organization"><PanelHeader id="organization" title="Organization Details" />
    <form onSubmit={save} className="space-y-5 px-5 pb-5 pt-3">
      <div className="grid gap-5 sm:grid-cols-2">
        <label><span className={label}>Company Name</span><input required className={field} value={form.name} onChange={set("name")} /></label>
        {keys.map((k) => <label key={k}><span className={label}>{names[k]}</span><input className={field} value={form[k]} onChange={set(k)} /></label>)}
        <label className="sm:col-span-2"><span className={label}>About Company</span><textarea rows={5} className={field} value={form.about} onChange={set("about")} /></label>
      </div>
      {error && <Notice tone="bad">{error}</Notice>}
      <div className="flex flex-wrap gap-2"><button className={button.primary} disabled={busy}>{busy ? "Saving..." : "Save Changes"}</button><button type="button" className={button.secondary} disabled={busy} onClick={cancel}>Cancel</button></div>
    </form></Panel>;
}
