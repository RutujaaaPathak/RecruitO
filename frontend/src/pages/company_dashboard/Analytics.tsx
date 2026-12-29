import { useCallback, useEffect, useState } from "react";
import CompanyLayout from "./CompanyLayout";
import { api } from "../../lib/api";
import { useAccess } from "./hiring/shared";
import { Reports } from "./hiring/Reports";
import { trend, type ApplicationData, type JobData } from "./metrics";
import { Notice, PageHeader, Panel, PanelHeader, Placeholder } from "../../components/system";
import { Bars, Columns } from "../../components/system/charts";

const shown = 10;
const count = (n: number) => `${n} ${n === 1 ? "application" : "applications"}`;

export default function Analytics() {
  const { access, can } = useAccess();
  const [apps, setApps] = useState<ApplicationData[] | null>(null);
  const [jobs, setJobs] = useState<JobData[] | null>(null);
  const [failed, setFailed] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [now] = useState(() => Date.now());

  const load = useCallback(async (live: () => boolean = () => true): Promise<void> => {
    setLoading(true);
    const [a, j] = await Promise.allSettled([api.get<ApplicationData[]>("/applications"), api.get<JobData[]>("/jobs")]);
    if (!live()) return;
    if (a.status === "fulfilled") setApps(a.value);
    if (j.status === "fulfilled") setJobs(j.value);
    setFailed([...(a.status === "rejected" ? ["applications"] : []), ...(j.status === "rejected" ? ["jobs"] : [])]);
    setLoading(false);
  }, []);
  useEffect(() => {
    let mounted = true;
    void load(() => mounted);
    return () => { mounted = false; };
  }, [load]);

  const months = apps && trend(apps, "months", now).points.slice(-6);
  const total = months?.reduce((sum, m) => sum + m.value, 0) ?? 0;
  const ranked = jobs && [...jobs].sort((a, b) => (b.applicant_count ?? 0) - (a.applicant_count ?? 0));
  const top = ranked?.[0];
  const scores = (apps ?? []).flatMap((a) => (a.match_score == null ? [] : [a.match_score]));
  const unscored = (apps?.length ?? 0) - scores.length;

  return (
    <CompanyLayout>
      <div className="mx-auto max-w-7xl space-y-6">
        <PageHeader title="Recruitment Analytics" text="Applications, demand per job and resume match." />

        {failed.length > 0 && (
          <Notice tone="bad">Your {failed.join(" and ")} could not be loaded. <button type="button" onClick={() => void load()} className="rc-focus rounded font-medium underline underline-offset-4">Retry</button></Notice>
        )}
        {loading && !apps && !jobs && <div role="status" className="grid gap-6 lg:grid-cols-2"><span className="sr-only">Loading analytics...</span><Placeholder className="h-80" /><Placeholder className="h-80" /></div>}

        {months && (
          <Panel aria-labelledby="trend">
            <PanelHeader id="trend" title="Applications Over Time" />
            <div className="space-y-5 px-5 pb-5">
              <p className="text-sm text-soft">{total ? `${count(total)} in the last 6 months.` : "No applications in the last 6 months. They appear here once candidates apply."}</p>
              {total > 0 && <Columns points={months} caption="Applications per month" unit={count} />}
            </div>
          </Panel>
        )}

        <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 lg:grid-cols-2">
          {ranked && (
            <Panel aria-labelledby="demand">
              <PanelHeader id="demand" title="Applicants Per Job Role" />
              <div className="space-y-5 px-5 pb-5">
                <p className="text-sm text-soft">{!ranked.length ? "Post your first job to see demand per role." : top?.applicant_count ? `${top.title} has the most applicants (${top.applicant_count}).` : "No job has applicants yet."}</p>
                {!!top?.applicant_count && <Bars rows={ranked.slice(0, shown).map((j) => ({ id: j.id, name: j.title, value: j.applicant_count ?? 0 }))} />}
                {!!top?.applicant_count && ranked.length > shown && <p className="text-sm text-faint">The {shown} jobs with the most applicants, of {ranked.length}.</p>}
              </div>
            </Panel>
          )}
          {apps && (
            <Panel aria-labelledby="scores">
              <PanelHeader id="scores" title="Candidate Match Score Distribution" />
              <div className="space-y-5 px-5 pb-5">
                <p className="text-sm text-soft">How closely resumes fit the job text. It does not predict a hiring result.</p>
                {scores.length > 0 ? <Bars rows={[
                  { name: "80 to 100%", value: scores.filter((s) => s >= 80).length },
                  { name: "60 to 79%", value: scores.filter((s) => s >= 60 && s < 80).length },
                  { name: "Below 60%", value: scores.filter((s) => s < 60).length },
                ]} /> : <p className="text-sm text-soft">No application has a match score yet.</p>}
                {scores.length > 0 && unscored > 0 && <p className="text-sm text-faint">{count(unscored)} without a score {unscored === 1 ? "is" : "are"} not included.</p>}
              </div>
            </Panel>
          )}
        </div>

        {access && can("analytics") && <Reports />}
      </div>
    </CompanyLayout>
  );
}
