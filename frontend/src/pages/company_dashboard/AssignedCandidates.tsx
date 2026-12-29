import { useCallback, useEffect, useMemo, useState } from "react";
import { Search, Trash2, UserPlus  } from "lucide-react";
import { api } from "../../lib/api";
import { formatDateTime } from "../../lib/assessments";
import {
  ASSIGNMENT_STATUS_LABELS,
  AssessmentAssignment,
  assignmentStatusBadgeClass,
  assignCandidates,
  listAssignments,
  removeAssignment,
} from "../../lib/assignments";
import { Notice } from "../../components/system";
import { ConfirmDelete, Modal } from "../../components/system/Modal";
import { badge, button, field, heading,  table } from "../../components/system/styles";

interface ApplicationOut {
  id: number;
  job_id: number;
  user_id: number;
  status: string;
  match_score?: number | null;
  created_at: string;
  job_title?: string | null;
  company_name?: string | null;
  applicant_name?: string | null;
  applicant_email?: string | null;
  applicant_phone?: string | null;
  applicant_skills?: string[] | null;
}

interface CandidateOption {
  user_id: number;
  name: string;
  email: string;
  phone: string | null;
  jobTitles: string[];
}

function buildCandidatePool(applications: ApplicationOut[]): CandidateOption[] {
  const byUser = new Map<number, CandidateOption>();
  for (const application of applications) {
    const jobTitle = application.job_title || "Unknown role";
    const existing = byUser.get(application.user_id);
    if (existing) {
      if (!existing.jobTitles.includes(jobTitle)) {
        existing.jobTitles.push(jobTitle);
      }
      continue;
    }
    byUser.set(application.user_id, {
      user_id: application.user_id,
      name: application.applicant_name || "Candidate",
      email: application.applicant_email || "",
      phone: application.applicant_phone ?? null,
      jobTitles: [jobTitle],
    });
  }
  return [...byUser.values()].sort((a, b) => a.name.localeCompare(b.name));
}

const inputClass = field;

const iconButtonClass = button.icon;

export default function AssignedCandidates({
  assessmentId,
  onChanged,
}: {
  assessmentId: number;
  onChanged?: () => void;
}): JSX.Element {
  const [assignments, setAssignments] = useState<AssessmentAssignment[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [showAssignModal, setShowAssignModal] = useState<boolean>(false);
  const [allCandidates, setAllCandidates] = useState<CandidateOption[]>([]);
  const [candidatesLoading, setCandidatesLoading] = useState<boolean>(false);
  const [candidatesError, setCandidatesError] = useState<string | null>(null);
  const [search, setSearch] = useState<string>("");
  const [jobFilter, setJobFilter] = useState<string>("all");
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());
  const [assigning, setAssigning] = useState<boolean>(false);
  const [assignFormError, setAssignFormError] = useState<string | null>(null);

  const [assignmentToRemove, setAssignmentToRemove] =
    useState<AssessmentAssignment | null>(null);
  const [removing, setRemoving] = useState<boolean>(false);
  const [removeError, setRemoveError] = useState<string | null>(null);

  const refresh = useCallback(async (): Promise<void> => {
    try {
      const data = await listAssignments(assessmentId);
      setAssignments(data);
      setError(null);
    } catch (e) {
      setError(
        e instanceof Error ? e.message : "Failed to load assigned candidates"
      );
    }
  }, [assessmentId]);

  useEffect(() => {
    refresh().finally(() => setLoading(false));
  }, [refresh]);

  const reloadCandidates = useCallback(async (): Promise<void> => {
    setCandidatesLoading(true);
    setCandidatesError(null);
    try {
      const applications = await api.get<ApplicationOut[]>("/applications");
      setAllCandidates(buildCandidatePool(applications));
    } catch (e) {
      setCandidatesError(
        e instanceof Error ? e.message : "Failed to load candidates"
      );
    } finally {
      setCandidatesLoading(false);
    }
  }, []);

  const openAssignModal = (): void => {
    setAssignFormError(null);
    setSearch("");
    setJobFilter("all");
    setSelectedIds(new Set());
    setSuccess(null);
    setShowAssignModal(true);
    void reloadCandidates();
  };

  const assignedUserIds = useMemo(
    () => new Set(assignments.map((a) => a.candidate_id)),
    [assignments]
  );

  const jobTitles = useMemo(() => {
    const titles = new Set<string>();
    for (const candidate of allCandidates) {
      for (const title of candidate.jobTitles) {
        titles.add(title);
      }
    }
    return [...titles].sort();
  }, [allCandidates]);

  const availableCandidates = useMemo(() => {
    const query = search.trim().toLowerCase();
    return allCandidates.filter((candidate) => {
      if (assignedUserIds.has(candidate.user_id)) return false;
      if (jobFilter !== "all" && !candidate.jobTitles.includes(jobFilter)) {
        return false;
      }
      if (query) {
        const haystack = [
          candidate.name,
          candidate.email,
          candidate.phone || "",
        ]
          .join(" ")
          .toLowerCase();
        if (!haystack.includes(query)) return false;
      }
      return true;
    });
  }, [allCandidates, assignedUserIds, search, jobFilter]);

  const availableIds = useMemo(
    () => new Set(availableCandidates.map((c) => c.user_id)),
    [availableCandidates]
  );

  useEffect(() => {
    setSelectedIds((prev) => {
      const next = new Set<number>();
      let changed = false;
      for (const id of prev) {
        if (availableIds.has(id)) {
          next.add(id);
        } else {
          changed = true;
        }
      }
      return changed ? next : prev;
    });
  }, [availableIds]);

  const allVisibleSelected =
    availableCandidates.length > 0 &&
    availableCandidates.every((c) => selectedIds.has(c.user_id));

  const toggleCandidate = (userId: number): void => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(userId)) {
        next.delete(userId);
      } else {
        next.add(userId);
      }
      return next;
    });
  };

  const toggleAllVisible = (): void => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (allVisibleSelected) {
        for (const candidate of availableCandidates) {
          next.delete(candidate.user_id);
        }
      } else {
        for (const candidate of availableCandidates) {
          next.add(candidate.user_id);
        }
      }
      return next;
    });
  };

  const handleAssign = async (): Promise<void> => {
    if (selectedIds.size === 0) return;

    setAssigning(true);
    setAssignFormError(null);
    setError(null);
    setSuccess(null);
    try {
      const ids = [...selectedIds].sort((a, b) => a - b);
      const created = await assignCandidates(assessmentId, ids);
      setSuccess(
        `Assigned ${created.length} candidate${
          created.length === 1 ? "" : "s"
        } to this assessment.`
      );
      setShowAssignModal(false);
      setSelectedIds(new Set());
      await refresh();
      onChanged?.();
    } catch (e) {
      const status = (e as { status?: number }).status;
      if (status === 409) {
        // Atomic backend: nothing was applied. Re-sync so already-assigned
        // candidates drop out of the pool instead of a partial success.
        await refresh();
        onChanged?.();
        setAssignFormError(
          "Some candidates were already assigned to this assessment, so none were assigned. The list has been refreshed."
        );
      } else if (status === 404) {
        setAssignFormError(
          "One or more selected candidates were not found, so none were assigned."
        );
      } else if (status === 403) {
        setAssignFormError(
          "You do not have permission to assign candidates to this assessment."
        );
      } else {
        setAssignFormError(
          e instanceof Error ? e.message : "Failed to assign candidates"
        );
      }
    } finally {
      setAssigning(false);
    }
  };

  const handleRemove = async (): Promise<void> => {
    if (!assignmentToRemove) return;

    const name =
      assignmentToRemove.candidate_name || `Candidate ${assignmentToRemove.candidate_id}`;
    setRemoving(true);
    setRemoveError(null);
    try {
      await removeAssignment(assessmentId, assignmentToRemove.id);
      setAssignmentToRemove(null);
      setSuccess(`Removed ${name} from this assessment.`);
      await refresh();
      onChanged?.();
    } catch (e) {
      const status = (e as { status?: number }).status;
      if (status === 404) {
        setAssignmentToRemove(null);
        setError(
          "This assignment no longer exists; it may have been removed already."
        );
        await refresh();
        onChanged?.();
      } else if (status === 409) {
        setRemoveError(
          "This candidate has already started the assessment, so it can no longer be removed."
        );
        await refresh();
        onChanged?.();
      } else if (status === 403) {
        setRemoveError(
          "You do not have permission to remove this assignment."
        );
      } else {
        setRemoveError(
          e instanceof Error ? e.message : "Failed to remove assignment"
        );
      }
    } finally {
      setRemoving(false);
    }
  };

  return (
    <div
      className="bg-surface border border-line rounded-xl overflow-hidden shadow-panel"
    >
      <div className="flex flex-wrap items-center justify-between gap-3 px-5 pb-3 pt-4">
        <h3 className={heading}>
          Assigned Candidates
        </h3>

        <button
          onClick={openAssignModal}
          className={button.primary}
        >
          <UserPlus size={16} />
          Assign Candidates
        </button>
      </div>

      {error && (
        <Notice tone="bad" onDismiss={() => setError(null)} dismissLabel="Dismiss error" className="mx-5 mb-4">{error}</Notice>
      )}

      {success && (
        <Notice tone="good" onDismiss={() => setSuccess(null)} dismissLabel="Dismiss message" className="mx-5 mb-4">{success}</Notice>
      )}

      {loading ? (
        <p className="px-5 pb-5 text-soft text-sm">
          Loading assigned candidates...
        </p>
      ) : assignments.length === 0 ? (
        <p className="px-5 pb-5 text-soft text-sm">
          No candidates are assigned to this assessment yet.
        </p>
      ) : (
        <div className="overflow-x-auto">
          <table className={table.root}>
            <thead className={table.head}
            >
              <tr>
                <th scope="col" className={table.th}>Candidate</th>
                <th scope="col" className={table.th}>Status</th>
                <th scope="col" className={table.th}>Assigned</th>
                <th scope="col" className={table.th}>Started</th>
                <th scope="col" className={table.th}>Submitted</th>
                <th scope="col" className={table.th}>Action</th>
              </tr>
            </thead>
            <tbody>
              {assignments.map((assignment) => {
                const removable = assignment.status === "assigned";
                const displayName =
                  assignment.candidate_name ||
                  `Candidate ${assignment.candidate_id}`;
                return (
                  <tr
                    key={assignment.id}
                    className={table.row}
                  >
                    <td className={table.td}>
                      <p className="font-medium text-ink">
                        {displayName}
                      </p>
                      <p className="text-xs text-soft">
                        {assignment.candidate_email}
                      </p>
                    </td>

                    <td className={table.td}>
                      <span
                        className={`${badge} ${assignmentStatusBadgeClass(
                          assignment.status
                        )}`}
                      >
                        {ASSIGNMENT_STATUS_LABELS[assignment.status]}
                      </span>
                    </td>

                    <td className={table.td + " whitespace-nowrap tabular-nums"}>
                      {formatDateTime(assignment.assigned_at)}
                    </td>
                    <td className={table.td + " whitespace-nowrap tabular-nums"}>
                      {assignment.started_at
                        ? formatDateTime(assignment.started_at)
                        : "—"}
                    </td>
                    <td className={table.td + " whitespace-nowrap tabular-nums"}>
                      {assignment.submitted_at
                        ? formatDateTime(assignment.submitted_at)
                        : "—"}
                    </td>

                    <td className={table.td}>
                      <button
                        onClick={() => {
                          setRemoveError(null);
                          setAssignmentToRemove(assignment);
                        }}
                        disabled={!removable}
                        title={
                          removable
                            ? "Remove assignment"
                            : "This candidate has already started the assessment"
                        }
                        aria-label={
                          removable ? "Remove assignment" : "Cannot remove"
                        }
                        className={iconButtonClass}
                      >
                        <Trash2 size={16} />
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {showAssignModal && (
        <Modal title="Assign Candidates" size="lg" busy={assigning} onClose={() => setShowAssignModal(false)} footer={<>
          <p className="mr-auto text-sm text-soft">{selectedIds.size} selected</p>
          <button type="button" onClick={() => setShowAssignModal(false)} disabled={assigning} className={button.secondary}>Cancel</button>
          <button type="button" onClick={handleAssign} disabled={assigning || selectedIds.size === 0} className={button.primary}>{assigning ? "Assigning..." : selectedIds.size > 0 ? `Assign (${selectedIds.size})` : "Assign"}</button>
        </>}>
            {assignFormError && (
              <p className="text-sm text-bad">
                {assignFormError}
              </p>
            )}

            <div className="flex flex-col md:flex-row gap-3">
              <div className="relative flex-1">
                <Search
                  size={16}
                  className="absolute left-3 top-1/2 -translate-y-1/2 text-faint pointer-events-none"
                />
                <input
                  type="text"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search by name or email"
                  className={`${inputClass} pl-9`}
                />
              </div>

              <select
                value={jobFilter}
                onChange={(e) => setJobFilter(e.target.value)}
                className={`${inputClass} md:w-56`}
              >
                <option value="all">All roles</option>
                {jobTitles.map((title) => (
                  <option key={title} value={title}>
                    {title}
                  </option>
                ))}
              </select>
            </div>

            <div className="min-h-0">
              {candidatesLoading ? (
                <p className="text-sm text-soft">
                  Loading candidates...
                </p>
              ) : candidatesError ? (
                <div className="text-sm">
                  <p className="text-bad">
                    {candidatesError}
                  </p>
                  <button
                    onClick={() => void reloadCandidates()}
                    className={button.secondary + " mt-3"}
                  >
                    Retry
                  </button>
                </div>
              ) : availableCandidates.length === 0 ? (
                <p className="text-sm text-soft">
                  {allCandidates.length === 0
                    ? "No candidates available to assign yet. Candidates appear once they apply to your jobs."
                    : "All matching candidates are already assigned to this assessment."}
                </p>
              ) : (
                <div className="space-y-1">
                  <label
                    className="flex items-center gap-3 px-3 py-2 rounded-lg hover:bg-sunken/60 cursor-pointer"
                  >
                    <input
                      type="checkbox"
                      checked={allVisibleSelected}
                      onChange={toggleAllVisible}
                      className="h-4 w-4 shrink-0 accent-brand"
                    />
                    <span className="text-sm font-medium text-ink">
                      Select all {availableCandidates.length} available
                    </span>
                  </label>

                  {availableCandidates.map((candidate) => (
                    <label
                      key={candidate.user_id}
                      className="flex items-start gap-3 px-3 py-2 rounded-lg hover:bg-sunken/60 cursor-pointer"
                    >
                      <input
                        type="checkbox"
                        checked={selectedIds.has(candidate.user_id)}
                        onChange={() => toggleCandidate(candidate.user_id)}
                        className="mt-1 h-4 w-4 shrink-0 accent-brand"
                      />
                      <span className="min-w-0">
                        <span className="block text-sm font-medium text-ink">
                          {candidate.name}
                        </span>
                        <span className="block text-xs text-soft">
                          {candidate.email}
                          {candidate.phone && ` • ${candidate.phone}`}
                        </span>
                        <span className="block text-xs text-soft">
                          {candidate.jobTitles.join(", ")}
                        </span>
                      </span>
                    </label>
                  ))}
                </div>
              )}
            </div>
        </Modal>
      )}

      {assignmentToRemove && (
        <ConfirmDelete title="Remove Candidate?" confirm="Confirm Remove" working="Removing..." busy={removing} onClose={() => setAssignmentToRemove(null)} onConfirm={() => void handleRemove()}>
              <p>Remove{" "}{assignmentToRemove.candidate_name || `Candidate ${assignmentToRemove.candidate_id}`}{" "}from this assessment? They will no longer be able to take it.</p>
              {removeError && <p role="alert" className="text-bad">{removeError}</p>}
            </ConfirmDelete>
      )}
    </div>
  );
}