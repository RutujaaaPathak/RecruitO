import { Planner } from "../../components/InterviewSchedule";
import SkillVerification from "../../components/SkillVerification";
import { usePreferences, type CompanyPreferences } from "../../lib/usePreferences";
import { useEffect, useState } from "react";
import { useLocation, useParams, useNavigate } from "react-router-dom";
import CompanyLayout from "./CompanyLayout";
import { api } from "../../lib/api";
import { ApiApplication, toUIApplicant } from "./applicantsData";
import { useAccess } from "./hiring/shared";
import { BackButton, ButtonLink, Notice, PageHeader, Panel, PanelHeader, Placeholder, Progress, Tag } from "../../components/system";
import { button, chip, field, label, stateTone } from "../../components/system/styles";

export default function ApplicantDetail(): JSX.Element {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { state } = useLocation() as { state: { list?: string } | null };   // The filters of the list this page was opened from.
  const { access } = useAccess();

  const [app, setApp] = useState<ApiApplication | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const preferences=usePreferences<CompanyPreferences>();
  const [stageBusy,setStageBusy]=useState(false);
  const [stageNotice,setStageNotice]=useState("");
  async function setStage(stage:string) {
    setStageBusy(true);
    try {
      await api.put("/settings/applications/"+id+"/stage",{stage:stage||null});
      setApp(old=>old && {...old,hiring_stage:stage});
      setStageNotice("Hiring stage saved.");
    } catch(e) {setStageNotice(e instanceof Error?e.message:"Could not save stage.");}
    finally {setStageBusy(false);}
  }

  // Interview scheduling
  const [showSchedule, setShowSchedule] = useState(false);
  const [interviewDate, setInterviewDate] = useState("");
  const [interviewNotes, setInterviewNotes] = useState("");
  const [scheduling, setScheduling] = useState(false);
  const [scheduleMsg, setScheduleMsg] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);

  useEffect(() => {
    if (!id) return;
    api
      .get<ApiApplication>(`/applications/${id}`)
      .then(setApp)
      .catch((e) =>
        setError(e instanceof Error ? e.message : "Failed to load applicant")
      )
      .finally(() => setLoading(false));
  }, [id]);

  const applicant = app ? toUIApplicant(app) : null;

  const handleScheduleInterview = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!app || !interviewDate) return;
    setScheduling(true);
    setScheduleMsg(null);
    try {
      await api.post("/interviews", {
        application_id: app.id,
        request_key: crypto.randomUUID(),
        scheduled_at: new Date(interviewDate).toISOString(),
        notes: interviewNotes || undefined,
      });
      setScheduleMsg({ type: "success", text: "Interview scheduled!" });
      setShowSchedule(false);
      // Refresh the application to show updated status
      const updated = await api.get<ApiApplication>(`/applications/${id}`);
      setApp(updated);
    } catch (e) {
      setScheduleMsg({
        type: "error",
        text: e instanceof Error ? e.message : "Failed to schedule",
      });
    } finally {
      setScheduling(false);
    }
  };

  const back = <BackButton onClick={() => navigate("/company/applicants" + (state?.list ?? ""))}>Back to Applicants</BackButton>;

  if (loading) {
    return (
      <CompanyLayout>
        <div className="mx-auto max-w-7xl space-y-5">{back}<p role="status" className="sr-only">Loading...</p><Placeholder className="h-16 max-w-md" /><Placeholder className="h-72" /></div>
      </CompanyLayout>
    );
  }

  if (error || !applicant || !app) {
    return (
      <CompanyLayout>
        <div className="mx-auto max-w-7xl space-y-5">{back}<Notice tone="bad">{error || "Applicant not found."}</Notice></div>
      </CompanyLayout>
    );
  }

  const stages = preferences.data?.preferences.stages;
  return (
    <CompanyLayout>
      <div className="mx-auto max-w-7xl space-y-6">
        <div className="space-y-3">
          {back}
          <PageHeader title={applicant.name} text={`Applied for ${applicant.role}`}>
            {access && <ButtonLink to={`/company/pipeline?application=${app.id}`}>Open hiring workspace</ButtonLink>}
            {!showSchedule && <button type="button" onClick={() => setShowSchedule(true)} className={button.primary}>Schedule Interview</button>}
          </PageHeader>
        </div>

        {scheduleMsg && <Notice tone={scheduleMsg.type === "success" ? "good" : "bad"}>{scheduleMsg.text}</Notice>}

        <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
          <div className="min-w-0 space-y-6">
            {showSchedule && (
              <Panel aria-labelledby="schedule">
                <PanelHeader id="schedule" title="Schedule Interview" />
                <form onSubmit={handleScheduleInterview} className="space-y-4 px-5 pb-5 pt-2">
                  <label className="block"><span className={label}>Date &amp; Time</span>
                    <input type="datetime-local" value={interviewDate} onChange={(e) => setInterviewDate(e.target.value)} required className={field} /></label>
                  <label className="block"><span className={label}>Notes (optional)</span>
                    <textarea value={interviewNotes} onChange={(e) => setInterviewNotes(e.target.value)} placeholder="Meeting link, instructions, etc." rows={3} className={field} /></label>
                  <div className="flex flex-wrap gap-2">
                    <button type="submit" disabled={scheduling} className={button.primary}>{scheduling ? "Scheduling..." : "Confirm Schedule"}</button>
                    <button type="button" onClick={() => setShowSchedule(false)} className={button.secondary}>Cancel</button>
                  </div>
                </form>
              </Panel>
            )}
            {String(app.id)===id && <SkillVerification application={app}/>}
            <Planner key={app.id} application={app.id} done={()=>{
              api.get<ApiApplication>("/applications/"+app.id).then(setApp).catch(()=>setError("Reload applicant to refresh status."));
            }}/>
          </div>

          <div className="space-y-6">
            <Panel aria-labelledby="match">
              <PanelHeader id="match" title="Match Score"><Tag tone={stateTone[applicant.status]}><span className="capitalize">{applicant.status}</span></Tag></PanelHeader>
              <div className="space-y-3 px-5 pb-5 pt-2">
                {applicant.match === null ? <p className="text-sm text-soft">This resume was not scored.</p> : <>
                  <p className="text-[28px] font-semibold leading-none tracking-[-0.03em] tabular-nums">{applicant.match}%</p>
                  <Progress value={applicant.match} label="Match score" />
                  <p className="text-sm text-faint">How closely the resume fits the job text. It does not predict a hiring result.</p></>}
              </div>
            </Panel>
            {(app.applicant_email || app.applicant_phone) && (
              <Panel aria-labelledby="contact">
                <PanelHeader id="contact" title="Contact" />
                <div className="space-y-1 px-5 pb-5 pt-1 text-sm text-soft [overflow-wrap:anywhere]">{app.applicant_email && <p>{app.applicant_email}</p>}{app.applicant_phone && <p>{app.applicant_phone}</p>}</div>
              </Panel>
            )}
            <Panel aria-labelledby="stage">
              <PanelHeader id="stage" title="Internal hiring stage" />
              <div className="space-y-3 px-5 pb-5 pt-2 text-sm">
                {preferences.error && <button type="button" className={button.secondary} onClick={preferences.reload}>Retry loading hiring stages</button>}
                {!stages && !preferences.error && <Placeholder className="h-9" />}
                {stages && preferences.data && <>
                  <select aria-label="Internal hiring stage" className={field} disabled={stageBusy} value={app.hiring_stage || ""} onChange={e=>void setStage(e.target.value)}>
                    <option value="">Unassigned</option>
                    {app.hiring_stage && !stages.includes(app.hiring_stage) && <option>{app.hiring_stage}</option>}
                    {stages.map(stage=><option key={stage}>{stage}</option>)}
                  </select>
                  <p role="status" className="text-soft empty:hidden">{stageNotice}</p>
                  <p className="text-faint">Interview duration {preferences.data.preferences.duration} minutes</p>
                </>}
              </div>
            </Panel>
            <Panel aria-labelledby="skills">
              <PanelHeader id="skills" title="Candidate Skills" />
              <div className="flex flex-wrap gap-1.5 px-5 pb-5 pt-2">
                {app.applicant_skills?.length ? app.applicant_skills.map((skill, i) => <span key={i} className={chip}>{skill}</span>)
                  : <p className="text-sm text-soft">No skills listed on the candidate profile.</p>}
              </div>
            </Panel>
          </div>
        </div>
      </div>
    </CompanyLayout>
  );
}
