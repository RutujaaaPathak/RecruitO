import { BarChart3, Bookmark, Briefcase, Building2, ClipboardList, FileSignature, LayoutDashboard, ListChecks, MessageSquareText, Search, Settings, UserCog, Users, Video, Workflow } from "lucide-react";
import type { NavGroup, NavLinkItem } from "../shell";

/** `need` lists the permissions of which one is enough. `tools` marks pages that need the hiring update. */
type Entry = NavLinkItem & { need?: string[]; tools?: boolean };
type Rights = { can: (permission: string) => boolean; status?: number };

export const HOME = "/company/dashboard";

/** Every company page, in the order of hiring: run the process, find people, work as a team, learn from it. */
const groups: { label: string | null; items: Entry[] }[] = [
  { label: null, items: [{ name: "Dashboard", path: HOME, icon: LayoutDashboard }] },
  { label: "Hiring", items: [
    { name: "Job Postings", path: "/company/job-postings", icon: Briefcase, need: ["view"] },
    { name: "Applicants", path: "/company/applicants", icon: Users, need: ["applications"] },
    { name: "Recruitment Pipelines", path: "/company/pipeline", icon: Workflow, need: ["applications", "view"], tools: true },
    { name: "Assessments", path: "/company/assessments", icon: ClipboardList, need: ["assessments"] },
    { name: "Interviews", path: "/company/interview", icon: Video, need: ["interviews"] },
    { name: "Offers", path: "/company/offers", icon: FileSignature, need: ["offers", "approve"], tools: true },
  ] },
  { label: "Talent", items: [
    { name: "Discover Talent", path: "/company/talent", icon: Search, need: ["discover"], tools: true },
    { name: "Talent Pools", path: "/company/pools", icon: Bookmark, need: ["pools"], tools: true },
  ] },
  { label: "Team", items: [
    { name: "My Reviews", path: "/company/my-reviews", icon: ListChecks, need: ["evaluate"], tools: true },
    { name: "Hiring Team", path: "/company/team", icon: UserCog, tools: true },
  ] },
  { label: "Insights", items: [
    { name: "Analytics", path: "/company/analytics", icon: BarChart3, need: ["analytics"] },
    { name: "Assistant", path: "/company/assistant", icon: MessageSquareText, need: ["assistant"], tools: true },
  ] },
];

export const footer: NavLinkItem[] = [
  { name: "Company Profile", path: "/company/profile", icon: Building2 },
  { name: "Settings", path: "/company/setting", icon: Settings },
];

/** 503 means the database update for the hiring tools has not been applied yet. */
export const allowed = ({ need, tools }: Pick<Entry, "need" | "tools">, { can, status }: Rights) => (!tools || status !== 503) && (!need || need.some(can));

export const entriesFor = (rights: Rights): NavGroup[] =>
  groups.map(g => ({ ...g, items: g.items.filter(i => allowed(i, rights)) })).filter(g => g.items.length);

export function placeOf(pathname: string): { group: string | null; name: string } {
  for (const { label, items } of [...groups, { label: null, items: footer }]) {
    const item = items.find(i => pathname === i.path || pathname.startsWith(i.path + "/"));
    if (item) return { group: label, name: item.name };
  }
  return { group: null, name: "Dashboard" };
}
