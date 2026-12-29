import type { Tone } from "../../../components/system";

export type Skill = { name: string; importance: "mandatory" | "preferred" | "mentioned"; soft: boolean; state: "found" | "related" | "learning" | "missing"; line: string | null; listed: boolean; via: string | null };
export type Match = { application_id: number; has_resume: boolean; basis: "submitted" | "current"; ats_score: number | null; skills: Skill[] };
export type Meaning = { application_id: number; meaning_score: number | null; meaning_fallback: boolean };

type Level = { word: string; tone: Tone };
const levels = (value: number, strong: number, good: number, partial: number): Level =>
  value >= strong ? { word: "Strong", tone: "good" } : value >= good ? { word: "Good", tone: "brand" } : value >= partial ? { word: "Partial", tone: "warn" } : { word: "Low", tone: "bad" };
export const atsLevel = (value: number) => levels(value, 75, 50, 25);
/* On labelled test resumes strong matches average 71, fair ones 39 and unrelated ones 18. */
export const meaningLevel = (value: number) => levels(value, 60, 40, 25);

const list = (names: string[]) => names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
const few = (names: string[]) => names.length > 3 ? `${names.slice(0, 3).join(", ")} and ${names.length - 3} more` : list(names);

/** One plain sentence about the skills of a job. */
export function verdict(skills: Skill[]) {
  const main = skills.some(s => s.importance === "mandatory") ? skills.filter(s => s.importance === "mandatory") : skills;
  const kind = main === skills ? "skills this job mentions" : "required skills";
  const found = main.filter(s => s.state === "found"), missing = main.filter(s => s.state === "missing");
  if (found.length === main.length) return main.length === 1 ? `Your resume names ${found[0].name}, the one skill asked for.` : `Your resume names all ${main.length} ${kind}.`;
  return `Your resume names ${found.length} of ${main.length} ${kind}.${missing.length ? ` Not found: ${few(missing.map(s => s.name))}.` : ""}`;
}

/** What the candidate can do next, most useful first. Never suggests adding a skill they do not have. */
export function advice(skills: Skill[]) {
  const listed = skills.filter(s => s.listed && !s.soft).map(s => s.name), related = skills.filter(s => s.state === "related");
  const missing = skills.filter(s => s.state === "missing" && s.importance === "mandatory").map(s => s.name), out: string[] = [];
  if (listed.length) out.push(`${few(listed)} ${listed.length > 1 ? "are" : "is"} only in a list. Describe where you used ${listed.length > 1 ? "them" : "it"} in a project or job.`);
  for (const s of related.slice(0, 2)) out.push(`You worked with ${s.via}, which involves ${s.name}. Write ${s.name} too, if that is accurate.`);
  if (missing.length) out.push(`If you know ${few(missing)}, add where you used ${missing.length > 1 ? "them" : "it"}. If not, learn ${missing.length > 1 ? "them" : "it"} first.`);
  return out;
}
