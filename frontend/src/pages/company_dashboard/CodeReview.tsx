import { useState } from "react";
import { Code2 } from "lucide-react";
import { api } from "../../lib/api";

type Question = { question: number; submissions: number };
type Run = { id: number; version: string; created: string };
type Pair = {
  left: number; right: number; language: string; score: number; priority: boolean;
  tokens: number; normalized: number; structural: number; containment: number;
  limited_support?: boolean; helper_only?: boolean; group_size?: number;
  shared: number; cohort: number; regions: number[][];
};
type Report = Run & {
  pairs: Pair[]; submissions: number; possible: number; compared: number; matches: number;
  clusters?: { language: string; assignments: number[] }[];
  recovered_java?: number; stale: boolean; common: number; excluded: Record<string, number>;
};
type Snippet = { left: string; right: string };

const field = "rounded-lg border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-800 px-3 py-2 max-w-full";
const action = "rounded-lg bg-indigo-600 px-4 py-2 text-white font-medium hover:bg-indigo-700 disabled:opacity-50";

export default function CodeReview({ assessmentId }: { assessmentId: number }) {
  const base = "/assessments/" + assessmentId + "/similarity";
  const [questions, setQuestions] = useState<Question[]>([]);
  const [qid, select] = useState(0);
  const [runs, setRuns] = useState<Run[]>([]);
  const [report, show] = useState<Report>();
  const [index, pick] = useState(0);
  const [code, reveal] = useState<Snippet[]>();
  const [busy, loading] = useState(false);
  const [message, notify] = useState("");
  const pair = report?.pairs[index];

  async function request(task: () => Promise<void>) {
    loading(true);
    notify("");
    reveal(undefined);
    try { await task(); }
    catch (error) {
      const status = (error as { status?: number })?.status;
      if (status === 409) show(current => current && { ...current, stale: true });
      if (status === 401 || status === 403 || status === 404) {
        show(undefined);
        setRuns([]);
        setQuestions([]);
        select(0);
      }
      notify(error instanceof Error ? error.message : "Review unavailable. Retry shortly.");
    }
    finally { loading(false); }
  }

  async function open(id: number, scan = false) {
    select(id);
    show(undefined);
    setRuns([]);
    pick(0);
    if (!id) return;
    const url = base + "/" + id;
    const run = scan ? await api.post<Run>(url) : undefined;
    const history = await api.get<Run[]>(url);
    setRuns(history);
    const latest = run ?? history[0];
    if (latest) show(await api.get<Report>(url + "/" + latest.id));
  }

  return <section className="rounded-2xl bg-white dark:bg-gray-900 border dark:border-gray-700 p-5 text-sm text-gray-800 dark:text-gray-200 space-y-4">
    <div className="flex flex-wrap gap-3 justify-between items-center">
      <h2 className="flex items-center gap-2 text-lg font-semibold"><Code2 size={20}/> Coding similarity review</h2>
      <button className={field} disabled={busy} onClick={() => request(async () => {
        const items = await api.get<Question[]>(base);
        setQuestions(items);
        await open(items[0]?.question ?? 0);
        if (!items.length) notify("No eligible submitted coding answers yet.");
      })}>{questions.length ? "Refresh questions" : "Review submissions"}</button>
    </div>
    <p>Compare final answers to the same problem version in the same language. Similarity alone cannot establish copying. Review shared templates, standard algorithms and the candidate’s explanation before making any decision.</p>
    {busy && <p role="status">Loading comparison…</p>}
    {message && <p role="alert" className="text-amber-700 dark:text-amber-300">{message}</p>}
    {!!qid && <fieldset disabled={busy} className="flex flex-wrap gap-3 items-center">
      <select aria-label="Coding problem" className={field} value={qid} onChange={e => request(() => open(Number(e.target.value)))}>
        {questions.map(q => <option key={q.question} value={q.question}>Question #{q.question} · {q.submissions} submitted</option>)}
      </select>
      <button className={action} onClick={() => request(() => open(qid,true))}>Run comparison</button>
      {runs.length > 0 && <select aria-label="Comparison history" className={field} value={report?.id ?? ""} onChange={e => {
        const id = e.target.value;
        void request(async () => { pick(0); show(await api.get<Report>(base+"/"+qid+"/"+id)); });
      }}>
        {runs.map(r => <option value={r.id} key={r.id}>#{r.id} · {new Date(r.created).toLocaleString()} · {r.version}</option>)}
      </select>}
    </fieldset>}
    {report && <>
      {report.stale && <p role="status" className="font-semibold">Historical comparison. Submissions or eligibility changed. Run again to see current excerpts.</p>}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
        {Object.entries({"Submissions": report.submissions, "Eligible pairs": report.possible,
          "Pairs screened": report.compared, "Pairs with evidence": report.matches}).map(([label,value]) =>
          <div key={label} className="rounded-xl p-3 bg-gray-50 dark:bg-gray-800"><strong className="block text-xl">{value}</strong>{label}</div>)}
      </div>
      {!!report.recovered_java && <p>Recovered {report.recovered_java} Java submissions with separator lines between declarations or a missing final class brace. Check the original layout before review. Parsing does not confirm compilation.</p>}
      <p>{report.common} frequent patterns discounted. {Object.entries(report.excluded).map(([reason,n]) => n+" "+reason+". ")}
        Showing {report.pairs.length} eligible matches, up to 100 per comparison. Short copies and widespread matches can be missed.</p>
      {report.clusters?.map(group => <details key={group.assignments[0]}>
        <summary className="cursor-pointer font-medium">{group.language} · {group.assignments.length} assignments share the same normalized solution</summary>
        <p>Check standard solutions and shared templates before drawing conclusions. One representative pair per group is included before the 100-pair limit.</p>
        <p className="break-words">{group.assignments.map(id => "#"+id).join(", ")}</p>
      </details>)}
      {pair && <fieldset disabled={busy} className="min-w-0 space-y-3">
        <select className={field} aria-label="Submission pair" value={index} onChange={e => { pick(+e.target.value); reveal(undefined); }}>
          {report.pairs.map((p,i) => <option value={i} key={i}>Assignments #{p.left} / #{p.right} · {p.language} · {p.score}% · {p.priority ? "Review first" : "Context only"}</option>)}
        </select>
        {pair.limited_support && <p>Context only. The structure overlaps, but the original tokens and pattern coverage provide limited support. Check for a standard algorithm.</p>}
        {pair.helper_only && <p>Shared functions dominate this match. The remaining code has limited overlap. Check for starter code.</p>}
        {pair.group_size && <p>Representative of {pair.group_size} normalized solutions. Includes patterns counted before cohort filtering. Human review only.</p>}
        <p>Normalized patterns {pair.normalized}% × 55% · Syntax structure {pair.structural}% × 30% · Original tokens {pair.tokens}% × 15%</p>
        <p>{pair.shared} shared 12-token patterns cover {pair.containment}% of the smaller pattern set. Compared within {pair.cohort} solutions. {pair.cohort < 6 && "Small sample. Common solutions may appear distinctive."}</p>
        <details><summary className="cursor-pointer font-medium">How review priority works</summary>
          {report.version === "syntax-7" ? <p>
            Short routines (30–69 tokens) can qualify with a complete identifier-consistent match, at least 18 distinct shared patterns, 65% syntax overlap and a single return with computational evidence. The longer submission must be at most twice as long.
            Otherwise review normally requires 70 tokens and 28 patterns. Python can qualify at 60 tokens with deeply nested control flow or 50 with multiple calls and nearly complete coverage.
            Shared patterns must cover 35% of the shorter token count. An index of 70, or 65 with 75% token overlap, or 80% containment with 60% syntax overlap is required.
            Very similar syntax (90% or more) with under 60% token overlap and under 80% containment stays context only. Check standard algorithms, shared functions and templates before drawing conclusions. The index cannot establish misconduct.
          </p> : ["syntax-5","syntax-6"].includes(report.version) ? <p>
            Review priority normally requires 70 tokens per solution. Python qualifies at 60 tokens with three nested control structures on both sides, or 50 with at least two calls per side, 95% pattern containment and 75% syntax overlap.
            {report.version === "syntax-6" && " A 40–59 token Python routine with control flow can also qualify when the entire normalized routine matches, containment is complete and syntax overlap reaches 75%. Partial single-pass library matches with weak token evidence stay context only. "}
            At least 28 shared patterns must cover 35% of the shorter token count. The index must reach 70, or 65 with 75% original token overlap. Alternatively, 80% containment and 60% syntax overlap qualify.
            Group representatives and matches dominated by shared functions stay context only. The index cannot establish authorship or misconduct.
          </p> : <p>Review first requires at least 70 tokens on each side {report.version === "syntax-4" && "(60 for Python solutions with three nested control structures on both sides) "}and at least 28 shared patterns covering 35% of the shorter token count, plus a score of 65% or both 80% coverage and 60% syntax overlap. {report.version === "syntax-4" && "Group representatives and matches dominated by shared helper functions are context only."} These are heuristic thresholds. Names are normalized. Comments and imports are ignored. Published DSA guide patterns are removed from normalized evidence. No authorship or AI origin is inferred.</p>}
        </details>
        {!report.stale && <button className={action} onClick={() => code ? reveal(undefined) : request(async () => {
          reveal(await api.get<Snippet[]>(base+"/"+qid+"/"+report.id+"?pair="+index));
        })}>{code ? "Hide excerpts" : "Compare matched regions"}</button>}
        {code && <p>Up to five matching spans with surrounding line text, limited to 4,000 characters per side.</p>}
        {code?.map((block,i) => <div key={i} className="grid gap-3 md:grid-cols-2">
          {(["left","right"] as const).map((side,k) => <div key={side} className="min-w-0">
            <p className="font-medium">Assignment #{pair[side]} · Lines {pair.regions[i][2*k]}–{pair.regions[i][2*k+1]}</p>
            <pre dir="ltr" className="mt-2 rounded-lg bg-slate-950 text-emerald-200 p-3 overflow-auto max-h-72 text-xs">{block[side]}</pre>
          </div>)}
        </div>)}
      </fieldset>}
    </>}
  </section>;
}
