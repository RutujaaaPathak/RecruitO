import { BookOpen, Bot, Briefcase, CalendarClock, ClipboardCheck, Dumbbell, Eye, FileText, FolderGit2, GraduationCap, Handshake, LayoutDashboard, Mail, Route, Send, Settings, UserRound } from "lucide-react";
import type { NavGroup, NavLinkItem } from "../shell";

const at = (path: string) => "/dashboard" + path;

/** Every candidate page, in the order of a job search: find work, show yourself, get better. */
export const groups: NavGroup[] = [
  { label: null, items: [{ name: "Dashboard", path: at(""), icon: LayoutDashboard }] },
  { label: "Job search", items: [
    { name: "Jobs", path: at("/jobs"), icon: Briefcase },
    { name: "Internships", path: at("/internships"), icon: GraduationCap },
    { name: "Applications", path: at("/applications"), icon: Send },
    { name: "Company Assessments", path: at("/company-assessments"), icon: ClipboardCheck },
    { name: "Interview", path: at("/interview"), icon: CalendarClock },
    { name: "Company Invitations", path: at("/invitations"), icon: Mail },
    { name: "Offers and Joining", path: at("/offers"), icon: Handshake },
  ] },
  { label: "Your profile", items: [
    { name: "Profile", path: at("/profile"), icon: UserRound },
    { name: "Resume", path: at("/resume"), icon: FileText },
    { name: "Discoverability", path: at("/discoverability"), icon: Eye },
  ] },
  { label: "Grow", items: [
    { name: "Career Roadmap", path: at("/career-roadmap"), icon: Route },
    { name: "Learning Resources", path: at("/learning-resources"), icon: BookOpen },
    { name: "Projects", path: at("/projects"), icon: FolderGit2 },
    { name: "Mock Practice", path: at("/mock-practice"), icon: Dumbbell },
    { name: "AI Chatbot", path: at("/chatbot"), icon: Bot },
  ] },
];

export const settings: NavLinkItem = { name: "Settings", path: at("/settings"), icon: Settings };

/** Pages that are opened from Mock Practice and have no entry of their own. */
const inner: Record<string, string> = {
  "/mcq-assessment": "MCQ Assessment", "/coding-test": "Coding Test",
  "/aptitude-test": "Aptitude Test", "/technical-mcq-test": "Technical MCQ Test", "/video-interview": "Interview Practice",
};

export function placeOf(pathname: string): { group: string | null; name: string } {
  const path = pathname.replace(/\/+$/, "");
  for (const group of [...groups, { label: null, items: [settings] }]) {
    const item = group.items.find(i => i.path === path);
    if (item) return { group: group.label, name: item.name };
  }
  const name = inner[path.replace("/dashboard", "")];
  return name ? { group: "Mock Practice", name } : { group: null, name: "Dashboard" };
}
