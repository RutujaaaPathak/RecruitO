import { useNavigate, NavLink, Outlet } from "react-router-dom";
import { api } from "../../lib/api";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { useAuthStore } from "../../store/AuthStore";
import NotificationsBell from "../../components/NotificationsBell";

export default function DashboardLayout() {
  const navigate = useNavigate();
  const [menuOpen, setMenuOpen] = useState(false);
  const logout = useAuthStore((state) => state.logout);
  const name = useAuthStore((state) => state.name);

  // Initials for the avatar, derived from the logged-in user.
  const initials = name
    ? name
        .split(" ")
        .map((part) => part[0])
        .filter(Boolean)
        .slice(0, 2)
        .join("")
        .toUpperCase()
    : "U";

  useEffect(() => {
    let live = true;
    api.get<{preferences:{dark_mode:boolean}}>("/settings").then(({preferences}) => {
      if (live) document.documentElement.classList.toggle("dark", preferences.dark_mode);
    }).catch(() => { if (live) document.documentElement.classList.add("dark"); });
    return () => {live=false;};
  }, []);

  const navGroups: {
    label: string | null;
    items: { name: string; path: string }[];
  }[] = [
    {
      label: null,
      items: [
        { name: "Dashboard", path: "/dashboard" },
        { name: "Profile", path: "/dashboard/profile" },
        { name: "Jobs", path: "/dashboard/jobs" },
        { name: "Internships", path: "/dashboard/internships" },
        { name: "Applications", path: "/dashboard/applications" },
        { name: "Interview", path: "/dashboard/interview" },
        { name: "Resume", path: "/dashboard/resume" },
        { name: "Career Roadmap", path: "/dashboard/career-roadmap" },
        { name: "AI Chatbot", path: "/dashboard/chatbot" },
      ],
    },
    {
      label: "Company Assessments",
      items: [{ name: "Company Assessments", path: "/dashboard/company-assessments" }],
    },
    {
      label: "Mock Practice",
      items: [{ name: "Mock Practice", path: "/dashboard/mock-practice" }],
    },
    {
      label: null,
      items: [{ name: "Settings", path: "/dashboard/settings" }],
    },
  ];

  return (
    // The user dashboard pages are designed as a dark UI, so the shell always
    // uses a dark background regardless of the saved OS/app theme to keep the
    // inner content readable (fixes invisible text when "light" theme is set).
    <div className="flex min-h-screen bg-[#0f172a] text-white transition-colors duration-300">

      {/* ================= SIDEBAR ================= */}
      {menuOpen && (
        <button aria-label="Close navigation" className="fixed inset-0 z-40 bg-black/60 md:hidden"
          onClick={() => setMenuOpen(false)} />
      )}
      <aside className={`w-64 bg-slate-50 dark:bg-[#0b1120] text-slate-900 dark:text-white border-r border-slate-200 dark:border-white/5 p-6 flex-col ${
        menuOpen ? "flex fixed inset-y-0 left-0 z-50 overflow-y-auto md:static" : "hidden md:flex"
      }`}>
        <button className="md:hidden self-end p-2" onClick={() => setMenuOpen(false)}>Close menu</button>

        <h2 className="text-xl font-semibold mb-10 tracking-wide">
          RecruitO
        </h2>

        <nav className="space-y-2 flex-1">
          {navGroups.map((group) => (
            <div key={group.label ?? `core-${group.items[0].path}`} className="space-y-2">
              {group.label && (
                <p className="px-4 pt-4 text-[11px] font-semibold uppercase tracking-widest text-slate-500 dark:text-white/50">
                  {group.label}
                </p>
              )}
              {group.items.map((item) => (
                <NavLink
                  key={item.path}
                  to={item.path}
                  onClick={() => setMenuOpen(false)}
                  end={item.path === "/dashboard"}
                  className={({ isActive }) =>
                    `block px-4 py-2 rounded-lg transition-all ${
                      isActive
                        ? "bg-gradient-to-r from-violet-600 to-blue-600 text-white shadow-lg"
                        : "hover:bg-slate-200 dark:hover:bg-white/5"
                    }`
                  }
                >
                  {item.name}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>

        <Button
          variant="destructive"
          className="w-full mt-6"
          onClick={() => {
            logout();
            navigate("/signin");
          }}
        >
          Logout
        </Button>
      </aside>

      {/* ================= MAIN CONTENT ================= */}
      <div className="min-w-0 flex-1 p-4 sm:p-6 lg:p-10">

        {/* Top Header */}
        <div className="flex justify-between items-center mb-10 bg-slate-50 dark:bg-transparent text-slate-900 dark:text-white rounded-xl px-2 dark:px-0">
          <button aria-expanded={menuOpen} className="md:hidden px-2 py-3 text-violet-700 dark:text-violet-200" onClick={() => setMenuOpen(true)}>
              Menu
          </button>
          <h1 className="text-base font-semibold sm:text-3xl">
            User Dashboard
          </h1>

          {/* Notifications */}
          <NotificationsBell buttonClassName="hover:bg-slate-200 dark:hover:bg-white/5 text-gray-700 dark:text-gray-300" />

          {/* Profile Avatar */}
          <Avatar
            className="cursor-pointer hover:scale-105 transition"
            onClick={() => navigate("/dashboard/profile")}
          >
            <AvatarFallback>{initials}</AvatarFallback>
          </Avatar>
        </div>

        {/* Nested Routes Render Here */}
        <Outlet />
      </div>
    </div>
  );
}