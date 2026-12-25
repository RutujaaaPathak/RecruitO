// RecruitO ranking
import { useState } from "react";
import { api } from "../../lib/api";

type Applicant = { application_id: number; name: string };
type Result = Applicant & {
  rank: number | null; score: number | null;
  matched: string[]; missing: string[]; projects: string[]; certifications: string[];
  factors: { feature: string; imputed: boolean; impact: number }[];
};
type Run = {
  model: string; version: string; warning: string | null;
  items: Result[]; manual: Applicant[];
};

export default function JobRanking({ jobId }: { jobId: number }) {
  const [data, setData] = useState<Run>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const [query, setQuery] = useState("");
  async function run() {
    setBusy(true);
    setError(false);
    setData(undefined);
    setQuery("");
    try {
      setData(await api.post<Run>(`/jobs/${jobId}/ranking`));
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="mx-auto my-6 max-w-6xl rounded-2xl border border-gray-200 bg-white p-5 text-gray-900 dark:border-gray-700 dark:bg-gray-900 dark:text-gray-100">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-semibold">Applicant ranking</h2>
          <p className="text-sm opacity-80">Review all applicants. Ranking never changes an application status.</p>
        </div>
        <button type="button" disabled={busy} onClick={run}
          className="rounded-lg bg-indigo-600 px-4 py-2 font-medium text-white disabled:opacity-50">
          {busy ? "Comparing applicants…" : "Rank applicants"}
        </button>
      </div>
      {error && <p role="alert">Could not save a ranking. Check your access or try again.</p>}
      {data && <div aria-live="polite" className="mt-5 space-y-4 text-sm">
        <p className="font-semibold">{data.model} · {data.version.slice(0, 12)} · {data.items.length} results</p>
        {data.warning && <p>{data.warning}</p>}
        <p>{data.model === "ATS" ? "ATS uses filtered resume evidence and current requirements. Original application scores are unchanged." :
          "Relative model scores. Positive contributions raise the score and negative ones lower it. Neither is a hiring probability."}
          {" "}Unlisted skills may still be present. Job-specific assessment evidence is unavailable.</p>
        {!!data.manual.length && <p>Manual review needed before shortlisting (no usable application-time evidence) · {data.manual.map(x => x.name).join(", ")}</p>}
        {!!data.items.length && <input type="search" placeholder="Filter by applicant name" aria-label="Filter by applicant name"
          value={query} onChange={e => setQuery(e.target.value)} className="w-full rounded-lg border bg-transparent p-2" />}
        {data.items.filter(x => x.name.toLowerCase().includes(query.toLowerCase())).map(x =>
          <article key={x.application_id} className="rounded-xl border border-gray-200 p-4 dark:border-gray-700">
            <div className="flex flex-wrap justify-between gap-2 font-semibold">
              <span>{x.rank ? "#" + x.rank : "Manual review"} · {x.name} · Application {x.application_id}</span>
              <span>{x.score == null ? "Unscored" : data.model === "ATS" ? x.score + "/100" : x.score.toFixed(3)}</span>
            </div>
            <div className="mt-3 grid gap-2 sm:grid-cols-2">
              <p>Matched skills · {x.matched.join(", ") || "None identified"}</p>
              <p>Requirements to verify · {x.missing.join(", ") || "None identified"}</p>
              <p>Project skills · {x.projects.join(", ") || "No clear evidence"}</p>
              <p>Certification mentions · {x.certifications.join(", ") || "No clear evidence"}</p>
            </div>
            {x.factors.map(f => <p key={f.feature}>{f.feature} {f.imputed && "(estimated)"} · {f.impact > 0 ? "+" : ""}{f.impact}</p>)}
          </article>)}
      </div>}
    </section>
  );
}
