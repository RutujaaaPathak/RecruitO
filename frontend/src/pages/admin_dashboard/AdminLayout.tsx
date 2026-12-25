import { useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { Gauge, Database, Activity, Bell, BriefcaseBusiness, Building2, ChartNoAxesCombined, ClipboardCheck,
  FileDown, LayoutDashboard, LogOut, Menu, Settings, Users, Video, X } from "lucide-react";
import { useAuthStore } from "../../store/AuthStore";
import { MonitoringBadge, MonitoringProvider } from "./MLSignals";
import NotificationsBell from "../../components/NotificationsBell";

const sections = [
  ["Overview", "", LayoutDashboard], ["Users", "users", Users],
  ["Companies", "companies", Building2], ["Jobs", "jobs", BriefcaseBusiness],
  ["Applications", "applications", Activity], ["Interviews", "interviews", Video],
  ["Assessments", "assessments", ClipboardCheck], ["Match insights", "ai-insights", ChartNoAxesCombined],
  ["Data platform", "data-platform", Database],
  ["ML & fairness", "ml-monitoring", Gauge],
  ["Analytics & reports", "reports", FileDown], ["Notifications", "notifications", Bell],
  ["Settings & audit", "settings", Settings],
] as const;

export default function AdminLayout() {
  const [open, setOpen] = useState(false);
  const navigate = useNavigate();
  const logout = useAuthStore(state => state.logout);
  return <MonitoringProvider><div className="min-h-screen bg-[#0c1322] text-slate-100 lg:flex">
    <aside className="bg-[#0b1120] border-r border-white/10 lg:sticky lg:top-0 lg:h-screen lg:overflow-y-auto lg:w-60 lg:shrink-0">
      <div className="flex items-center justify-between p-5">
        <NavLink to="/admin" onClick={() => setOpen(false)} className="text-xl font-bold tracking-tight">
          Recruit<span className="text-violet-400">O</span> <span className="text-xs font-medium ml-1 text-slate-400">ADMIN</span>
        </NavLink>
        <button aria-label="Toggle navigation" aria-expanded={open} className="lg:hidden" onClick={() => setOpen(!open)}>{open ? <X /> : <Menu />}</button>
      </div>
      <nav aria-label="Administration" className={(open ? "block" : "hidden") + " lg:block px-3 space-y-1 pb-4"}>
        {sections.map(([name, path, Icon]) => <NavLink key={name} to={"/admin" + (path && "/" + path)} end={!path}
          onClick={() => setOpen(false)} className={({isActive}) => "flex items-center gap-3 px-4 py-3 rounded-xl text-sm " +
            (isActive ? "bg-gradient-to-r from-violet-600 to-blue-600 text-white" : "text-slate-300 hover:bg-white/5")}>
          <Icon size={17}/>{name}
        </NavLink>)}
        <button className="flex gap-3 items-center px-4 py-3 text-rose-300 text-sm" onClick={() => { logout(); navigate("/signin"); }}><LogOut size={17}/>Sign out</button>
      </nav>
    </aside>
    <main className="min-w-0 flex-1">
      <header className="flex items-center justify-between px-5 lg:px-9 py-3 border-b border-white/10 bg-slate-900">
        <span className="hidden sm:inline text-slate-400 text-sm">Platform administration</span>
        <div className="flex items-center gap-4"><MonitoringBadge/><NotificationsBell buttonClassName="hover:bg-white/5 text-gray-300" />
          <NavLink to="/admin/settings" className="text-violet-200 text-sm">My profile</NavLink>
        </div>
      </header>
      <div className="max-w-[1500px] mx-auto p-4 md:p-8"><Outlet /></div>
    </main>
  </div></MonitoringProvider>;
}
