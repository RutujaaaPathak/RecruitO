import { AlertTriangle, CheckCircle2, Clock, Loader2 } from "lucide-react";
import type { Job } from "../lib/execution";

/** The real state of a job in words. There is no percentage and no waiting time, because neither is known. */
export default function JobStatus({ job, onCancel }: { job: Job; onCancel?: () => void }) {
  const stuck = job.finished && !["succeeded", "cancelled"].includes(job.status);
  const Icon = stuck ? AlertTriangle : job.finished ? CheckCircle2 : job.status === "running" ? Loader2 : Clock;
  return (
    <div role="status" data-job={job.status} className={"mt-3 flex flex-wrap items-center gap-3 rounded-lg border px-4 py-3 text-sm " +
      (stuck || job.delayed || job.status === "retry_pending" ? "border-warn/25 bg-warn-tint text-warn" : "border-line bg-sunken text-ink")}>
      <Icon size={16} className={"shrink-0 " + (job.status === "running" ? "animate-spin motion-reduce:animate-none" : "")} aria-hidden />
      <span className="min-w-0 flex-1">
        {job.message}{job.status === "running" && job.total ? ` (${job.done ?? 0} of ${job.total} done)` : ""}
        {!job.finished && job.kind.endsWith("submit") && <span className="block text-xs text-faint">Your code is stored. You can go on, or leave this page.</span>}
      </span>
      {onCancel && !job.finished && <button type="button" onClick={onCancel} className="rounded-lg px-3 py-1.5 text-xs hover:bg-sunken">Cancel</button>}
    </div>
  );
}
