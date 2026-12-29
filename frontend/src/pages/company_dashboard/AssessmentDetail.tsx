import { useCallback, useEffect, useState } from "react";
import { useParams, useNavigate } from "react-router-dom";
import {
  ArrowDown,
  ArrowUp,
  ChevronDown,
  Pencil,
  Plus,
  Trash2,
} from "lucide-react";
import CompanyLayout from "./CompanyLayout";
import AssessmentFormFields from "./AssessmentFormFields";
import SectionQuestions from "./SectionQuestions";
import AssignedCandidates from "./AssignedCandidates";
import AssessmentResults from "./AssessmentResults";
import CodeReview from "./CodeReview";
import {
  AssessmentDetail as AssessmentDetailData,
  AssessmentFormState,
  AssessmentSection,
  ASSESSMENT_STATUS_LABELS,
  SECTION_TYPES,
  SECTION_TYPE_LABELS,
  SectionFormState,
  addSection,
  assessmentFormToPayload,
  assessmentStatusBadgeClass,
  assessmentToFormState,
  deleteAssessment,
  deleteSection,
  emptyAssessmentForm,
  emptySectionForm,
  formatDateTime,
  getAssessment,
  reorderSections,
  sectionFormToPayload,
  sectionToFormState,
  updateAssessment,
  updateSection,
  validateAssessmentForm,
  validateSectionForm,
} from "../../lib/assessments";
import { BackButton, Facts, Notice, PageHeader } from "../../components/system";
import { ConfirmDelete, Modal } from "../../components/system/Modal";
import { badge, button, field, heading, label, number } from "../../components/system/styles";

const inputClass = field;

const labelClass = label;

const iconButtonClass = button.icon;

export default function AssessmentDetail() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const assessmentId = Number(id);

  const [assessment, setAssessment] = useState<AssessmentDetailData | null>(
    null
  );
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const [isEditing, setIsEditing] = useState<boolean>(false);
  const [form, setForm] = useState<AssessmentFormState>(
    emptyAssessmentForm()
  );
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState<boolean>(false);

  const [showDeleteModal, setShowDeleteModal] = useState<boolean>(false);
  const [deleting, setDeleting] = useState<boolean>(false);

  const [sectionModal, setSectionModal] = useState<{
    mode: "add" | "edit";
    sectionId: number | null;
  } | null>(null);
  const [sectionForm, setSectionForm] = useState<SectionFormState>(
    emptySectionForm()
  );
  const [sectionError, setSectionError] = useState<string | null>(null);
  const [sectionBusy, setSectionBusy] = useState<boolean>(false);
  const [sectionToDelete, setSectionToDelete] =
    useState<AssessmentSection | null>(null);
  const [expandedSectionId, setExpandedSectionId] = useState<number | null>(
    null
  );

  const [actionError, setActionError] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);

  const loadAssessment = useCallback(
    async (initial: boolean): Promise<void> => {
      if (initial) {
        setLoading(true);
      }
      try {
        const data = await getAssessment(assessmentId);
        setAssessment(data);
        setError(null);
      } catch (e) {
        const message =
          e instanceof Error ? e.message : "Failed to load assessment";
        if (initial) {
          setError(message);
        } else {
          setActionError(message);
        }
      } finally {
        if (initial) {
          setLoading(false);
        }
      }
    },
    [assessmentId]
  );

  useEffect(() => {
    if (Number.isNaN(assessmentId)) {
      setError("Assessment not found.");
      setLoading(false);
      return;
    }
    loadAssessment(true);
  }, [assessmentId, loadAssessment]);

  const startEdit = (): void => {
    if (!assessment) return;
    setForm(assessmentToFormState(assessment));
    setFormError(null);
    setIsEditing(true);
  };

  const cancelEdit = (): void => {
    setIsEditing(false);
    setFormError(null);
  };

  const handleSave = async (): Promise<void> => {
    if (!assessment) return;

    const validationError = validateAssessmentForm(form);
    if (validationError) {
      setFormError(validationError);
      return;
    }

    setSaving(true);
    setFormError(null);
    setActionError(null);
    setSuccessMessage(null);
    try {
      const updated = await updateAssessment(
        assessment.id,
        assessmentFormToPayload(form)
      );
      setAssessment({ ...assessment, ...updated });
      setIsEditing(false);
      setSuccessMessage("Assessment updated successfully.");
    } catch (e) {
      setFormError(
        e instanceof Error ? e.message : "Failed to update assessment"
      );
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (): Promise<void> => {
    if (!assessment) return;
    setDeleting(true);
    setActionError(null);
    try {
      await deleteAssessment(assessment.id);
      navigate("/company/assessments");
    } catch (e) {
      setActionError(
        e instanceof Error ? e.message : "Failed to delete assessment"
      );
      setDeleting(false);
      setShowDeleteModal(false);
    }
  };

  const openAddSection = (): void => {
    setSectionForm(emptySectionForm());
    setSectionError(null);
    setSectionModal({ mode: "add", sectionId: null });
  };

  const openEditSection = (section: AssessmentSection): void => {
    setSectionForm(sectionToFormState(section));
    setSectionError(null);
    setSectionModal({ mode: "edit", sectionId: section.id });
  };

  const handleSectionSubmit = async (): Promise<void> => {
    if (!assessment || !sectionModal) return;

    const validationError = validateSectionForm(sectionForm);
    if (validationError) {
      setSectionError(validationError);
      return;
    }

    setSectionBusy(true);
    setSectionError(null);
    setActionError(null);
    setSuccessMessage(null);
    try {
      const payload = sectionFormToPayload(sectionForm);
      if (sectionModal.mode === "add") {
        await addSection(assessment.id, ["hr","technical_interview"].includes(payload.section_type)
          ? {...payload,settings:{generate_voice:true}} : payload);
      } else if (sectionModal.sectionId != null) {
        await updateSection(assessment.id, sectionModal.sectionId, payload);
      }
      await loadAssessment(false);
      setSectionModal(null);
      setSuccessMessage(
        sectionModal.mode === "add"
          ? "Section added successfully."
          : "Section updated successfully."
      );
    } catch (e) {
      setSectionError(
        e instanceof Error ? e.message : "Failed to save section"
      );
    } finally {
      setSectionBusy(false);
    }
  };

  const handleSectionDelete = async (): Promise<void> => {
    if (!assessment || !sectionToDelete) return;
    setSectionBusy(true);
    setActionError(null);
    setSuccessMessage(null);
    try {
      await deleteSection(assessment.id, sectionToDelete.id);
      await loadAssessment(false);
      setSectionToDelete(null);
      setSuccessMessage("Section deleted successfully.");
    } catch (e) {
      setActionError(
        e instanceof Error ? e.message : "Failed to delete section"
      );
      setSectionToDelete(null);
    } finally {
      setSectionBusy(false);
    }
  };

  const handleMove = async (
    index: number,
    direction: -1 | 1
  ): Promise<void> => {
    if (!assessment) return;
    const sections = assessment.sections;
    const target = index + direction;
    if (target < 0 || target >= sections.length) return;

    const ids = sections.map((section) => section.id);
    const moved = ids[index];
    ids[index] = ids[target];
    ids[target] = moved;

    setSectionBusy(true);
    setActionError(null);
    setSuccessMessage(null);
    try {
      await reorderSections(assessment.id, ids);
      await loadAssessment(false);
      setSuccessMessage("Sections reordered successfully.");
    } catch (e) {
      setActionError(
        e instanceof Error ? e.message : "Failed to reorder sections"
      );
    } finally {
      setSectionBusy(false);
    }
  };

  if (loading) {
    return (
      <CompanyLayout>
        <div className="mx-auto max-w-7xl space-y-6">
          <BackButton onClick={() => navigate("/company/assessments")}>Back to Assessments</BackButton>
          <p className="text-soft">
            Loading assessment...
          </p>
        </div>
      </CompanyLayout>
    );
  }

  if (error || !assessment) {
    return (
      <CompanyLayout>
        <div className="mx-auto max-w-7xl space-y-6">
          <BackButton onClick={() => navigate("/company/assessments")}>Back to Assessments</BackButton>
          <Notice tone="bad">{error || "Assessment not found."}</Notice>
        </div>
      </CompanyLayout>
    );
  }

  return (
    <CompanyLayout>
      <div className="mx-auto max-w-7xl space-y-6">

        {/* Back */}
        <BackButton onClick={() => navigate("/company/assessments")}>Back to Assessments</BackButton>

        {actionError && (
          <Notice tone="bad" onDismiss={() => setActionError(null)} dismissLabel="Dismiss error">{actionError}</Notice>
        )}

        {successMessage && (
          <Notice tone="good" onDismiss={() => setSuccessMessage(null)} dismissLabel="Dismiss message">{successMessage}</Notice>
        )}

        <PageHeader title={assessment.title} text={<span className="flex flex-wrap gap-2">
          <span className={badge + " " + assessmentStatusBadgeClass(assessment.status)}>{ASSESSMENT_STATUS_LABELS[assessment.status]}</span>
          {assessment.assessment_type && <span className={badge + " bg-brand-tint capitalize text-brand-ink"}>{assessment.assessment_type === "technical_mcq" ? "Technical MCQ" : assessment.assessment_type}</span>}
        </span>}>
          {!isEditing && <>
            <button type="button" onClick={() => setShowDeleteModal(true)} className={button.dangerOutline}><Trash2 size={16} aria-hidden />Delete</button>
            <button type="button" onClick={startEdit} className={button.primary}><Pencil size={16} aria-hidden />Edit</button>
          </>}
        </PageHeader>

        {/* Details / Edit Form */}
        {isEditing ? (
          <div className="bg-surface border border-line rounded-xl p-5 shadow-panel space-y-4">
            <h3 className={heading}>
              Edit Assessment
            </h3>

            <AssessmentFormFields form={form} onChange={setForm} />

            {formError && (
              <p className="text-sm text-bad">
                {formError}
              </p>
            )}

            <div className="flex gap-3 pt-2">
              <button
                onClick={handleSave}
                disabled={saving}
                className={button.primary}
              >
                {saving ? "Saving..." : "Save Changes"}
              </button>
              <button
                onClick={cancelEdit}
                disabled={saving}
                className={button.secondary}
              >
                Cancel
              </button>
            </div>
          </div>
        ) : (
          <div
            className="bg-surface border border-line rounded-xl p-5 shadow-panel"
          >
            <Facts items={[
              ["Duration", assessment.duration_minutes != null ? `${assessment.duration_minutes} minutes` : "Not set"],
              ["Starts At", formatDateTime(assessment.starts_at)],
              ["Ends At", formatDateTime(assessment.ends_at)],
              ["Candidates Assigned", assessment.assignments.length],
              ["Created On", formatDateTime(assessment.created_at)],
              ["Last Updated", formatDateTime(assessment.updated_at)],
            ]} />

            <div className="mt-6">
              <p className="text-soft text-sm mb-1">
                Description
              </p>
              <p className="text-ink text-sm">
                {assessment.description || "No description provided."}
              </p>
            </div>

            <div className="mt-4">
              <p className="text-soft text-sm mb-1">
                Instructions
              </p>
              <p className="text-ink text-sm whitespace-pre-wrap">
                {assessment.instructions || "No instructions provided."}
              </p>
            </div>
          </div>
        )}

        {/* Sections */}
        <div
          className="bg-surface border border-line rounded-xl overflow-hidden shadow-panel"
        >
          <div className="flex items-center justify-between px-5 py-4">
            <h3 className={heading}>
              Sections
            </h3>

            <button
              onClick={openAddSection}
              disabled={sectionBusy}
              className={button.primary}
            >
              <Plus size={16} />
              Add Section
            </button>
          </div>

          {assessment.sections.length === 0 ? (
            <p className="px-5 pb-6 text-soft text-sm">
              No sections yet. Add your first section.
            </p>
          ) : (
            <ul>
              {assessment.sections.map((section, index) => {
                const expanded = expandedSectionId === section.id;
                return (
                  <li
                    key={section.id}
                    className="border-t border-line"
                  >
                    <div className="flex flex-wrap items-center gap-4 px-5 py-4 hover:bg-sunken/60 transition">
                      <span className={number}>
                        {section.section_order}
                      </span>

                      <div className="min-w-40 flex-1">
                        <p className="text-sm font-medium text-ink">
                          {section.title}
                        </p>
                        <p className="text-xs text-soft">
                          {SECTION_TYPE_LABELS[section.section_type]}
                          {section.settings?.adaptive_v1 ? " • Adaptive (experimental)" : ""}
                          {section.marks != null && ` • ${section.marks} marks`}
                        </p>
                      </div>

                      <div className="flex items-center gap-1">
                        <button
                          onClick={() =>
                            setExpandedSectionId(expanded ? null : section.id)
                          }
                          disabled={sectionBusy}
                          aria-label={expanded ? "Hide questions" : "Show questions"}
                          className={iconButtonClass}
                        >
                          <ChevronDown
                            size={16}
                            className={`transition-transform ${
                              expanded ? "rotate-180" : ""
                            }`}
                          />
                        </button>

                        <button
                          onClick={() => handleMove(index, -1)}
                          disabled={sectionBusy || index === 0}
                          aria-label="Move section up"
                          className={iconButtonClass}
                        >
                          <ArrowUp size={16} />
                        </button>

                        <button
                          onClick={() => handleMove(index, 1)}
                          disabled={
                            sectionBusy ||
                            index === assessment.sections.length - 1
                          }
                          aria-label="Move section down"
                          className={iconButtonClass}
                        >
                          <ArrowDown size={16} />
                        </button>

                        <button
                          onClick={() => openEditSection(section)}
                          disabled={sectionBusy}
                          aria-label="Edit section"
                          className={iconButtonClass}
                        >
                          <Pencil size={16} />
                        </button>

                        <button
                          onClick={() => setSectionToDelete(section)}
                          disabled={sectionBusy}
                          aria-label="Delete section"
                          className={iconButtonClass}
                        >
                          <Trash2 size={16} />
                        </button>
                      </div>
                    </div>

                    {expanded && (
                      <div className="border-t border-line bg-sunken px-5 py-5">
                        {Array.isArray(section.settings?.voice_round_v1) ?
                          <ol className="list-decimal pl-5 space-y-3">
                            {section.settings.voice_round_v1.map((item,index)=>
                              <li key={index}>{item.question_text} <small>({item.generated_by === "llm" ? "AI" : "Local"})</small></li>)}
                          </ol> : <SectionQuestions
                          assessmentId={assessment.id}
                          section={section}
                        />}
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        {/* Assigned Candidates */}
        <AssignedCandidates
          assessmentId={assessment.id}
          onChanged={() => loadAssessment(false)}
        />

        {assessment.sections.some(s => s.section_type === "coding") &&
          <CodeReview key={assessment.id} assessmentId={assessment.id} />}

        {/* Results */}
        <AssessmentResults
          assessmentId={assessment.id}
          refreshSignal={assessment.assignments.length}
        />

        {/* Add / Edit Section Modal */}
        {sectionModal && (
          <Modal title={sectionModal.mode === "add" ? "Add Section" : "Edit Section"} busy={sectionBusy} onClose={() => setSectionModal(null)}>
              <div>
                <label className={labelClass}>Section Type</label>
                <select
                  value={sectionForm.section_type}
                  onChange={(e) =>
                    setSectionForm({
                      ...sectionForm,
                      section_type: e.target
                        .value as SectionFormState["section_type"],
                    })
                  }
                  className={inputClass}
                >
                  {SECTION_TYPES.map((type) => (
                    <option key={type} value={type}>
                      {SECTION_TYPE_LABELS[type]}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className={labelClass}>Title *</label>
                <input
                  type="text"
                  value={sectionForm.title}
                  onChange={(e) =>
                    setSectionForm({ ...sectionForm, title: e.target.value })
                  }
                  placeholder="Section title"
                  className={inputClass}
                />
              </div>

              <div>
                <label className={labelClass}>Marks</label>
                <input
                  type="number"
                  min={0}
                  step={1}
                  value={sectionForm.marks}
                  onChange={(e) =>
                    setSectionForm({ ...sectionForm, marks: e.target.value })
                  }
                  placeholder="e.g. 20"
                  className={inputClass}
                />
              </div>

              {["aptitude","technical"].includes(sectionForm.section_type) &&
                <fieldset className="space-y-3 rounded-lg border border-line p-4 text-sm text-ink">
                  <label className="flex items-center gap-2 font-semibold">
                    <input type="checkbox" checked={!!sectionForm.adaptive}
                      onChange={e=>setSectionForm({...sectionForm, adaptive:e.target.checked})}/>
                    Adaptive questions · experimental
                  </label>
                  {sectionForm.adaptive && <>
                    <p>Use one section. Set duration on the assessment. Add more approved MCQs than the limit, across multiple difficulties.</p>
                    <label className="block">Question limit
                      <input type="number" className={inputClass} min={3} max={60} value={sectionForm.limit ?? "10"}
                        onChange={e=>setSectionForm({...sectionForm,limit:e.target.value})}/>
                    </label>
                    <label className="block">Required categories, comma separated
                      <input className={inputClass} placeholder="Blank includes all categories" value={sectionForm.topics ?? ""}
                        onChange={e=>setSectionForm({...sectionForm,topics:e.target.value})}/>
                    </label>
                    <div className="grid grid-cols-2 gap-3">
                      {(["low","high"] as const).map(k=><label key={k}>{k==="low"?"Minimum":"Maximum"}
                        <select className={inputClass} value={sectionForm[k] ?? (k==="low"?"easy":"hard")}
                          onChange={e=>setSectionForm({...sectionForm,[k]:e.target.value})}>
                          {["easy","medium","hard"].map(v=><option key={v}>{v}</option>)}
                        </select>
                      </label>)}
                    </div>
                    <label className="block">Stop when every skill reaches
                      <select className={inputClass} value={sectionForm.precision ?? ""}
                        onChange={e=>setSectionForm({...sectionForm,precision:e.target.value})}>
                        <option value="">Use question limit only</option>
                        <option value="0.8">Posterior SD ≤ 0.8</option>
                        <option value="0.7">Posterior SD ≤ 0.7</option>
                        <option value="0.6">Posterior SD ≤ 0.6</option>
                      </select>
                    </label>
                    <p>Difficulty uses provisional labels. Precision is experimental. Raw scores may differ in difficulty.</p>
                  </>}
                </fieldset>}
              <button
                onClick={handleSectionSubmit}
                disabled={sectionBusy}
                className={button.primary + " w-full"}
              >
                {sectionBusy
                  ? "Saving..."
                  : sectionModal.mode === "add"
                    ? "Add Section"
                    : "Save Section"}
              </button>

              {sectionError && (
                <p className="text-sm text-bad text-center">
                  {sectionError}
                </p>
              )}
          </Modal>
        )}

        {/* Delete Assessment Modal */}
        {showDeleteModal && (
          <ConfirmDelete title="Delete Assessment?" confirm="Confirm Delete" working="Deleting..." busy={deleting} onClose={() => setShowDeleteModal(false)} onConfirm={() => void handleDelete()}>
              <p>This will permanently delete “{assessment.title}” along with its sections and assignments. This action cannot be undone.</p>
            </ConfirmDelete>
        )}

        {/* Delete Section Modal */}
        {sectionToDelete && (
          <ConfirmDelete title="Delete Section?" confirm="Confirm Delete" working="Deleting..." busy={sectionBusy} onClose={() => setSectionToDelete(null)} onConfirm={() => void handleSectionDelete()}>
              <p>This will permanently delete “{sectionToDelete.title}”. This action cannot be undone.</p>
            </ConfirmDelete>
        )}

      </div>
    </CompanyLayout>
  );
}
