import { Activity, Bell, BriefcaseBusiness, Building2, ChartNoAxesCombined, ClipboardCheck, Database, FileDown, Gauge, LayoutDashboard, Server, Settings, Users, Video } from "lucide-react";
import type { NavGroup, NavLinkItem } from "../shell";

export const HOME = "/admin";

export const groups: NavGroup[] = [
  { label: null, items: [{ name: "Overview", path: HOME, icon: LayoutDashboard }] },
  { label: "People and hiring", items: [
    { name: "Users", path: "/admin/users", icon: Users },
    { name: "Companies", path: "/admin/companies", icon: Building2 },
    { name: "Jobs", path: "/admin/jobs", icon: BriefcaseBusiness },
    { name: "Applications", path: "/admin/applications", icon: Activity },
    { name: "Interviews", path: "/admin/interviews", icon: Video },
    { name: "Assessments", path: "/admin/assessments", icon: ClipboardCheck },
  ] },
  { label: "Insights", items: [
    { name: "Match insights", path: "/admin/ai-insights", icon: ChartNoAxesCombined },
    { name: "Analytics & reports", path: "/admin/reports", icon: FileDown },
    { name: "ML & fairness", path: "/admin/ml-monitoring", icon: Gauge },
  ] },
  { label: "Platform", items: [
    { name: "Data platform", path: "/admin/data-platform", icon: Database },
    { name: "System health", path: "/admin/system-health", icon: Server },
    { name: "Notifications", path: "/admin/notifications", icon: Bell },
  ] },
];

export const footer: NavLinkItem[] = [{ name: "Settings & audit", path: "/admin/settings", icon: Settings }];

export function placeOf(pathname: string): { group: string | null; name: string } {
  const here = pathname.replace(/\/+$/, "");
  for (const { label, items } of [...groups, { label: null, items: footer }]) {
    const item = items.find(i => i.path === here);
    if (item) return { group: label, name: item.name };
  }
  return { group: null, name: "Overview" };
}
