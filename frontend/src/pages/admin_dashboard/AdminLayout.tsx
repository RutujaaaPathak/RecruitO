import { Suspense, useEffect, useRef, useState } from "react";
import { Outlet, useLocation } from "react-router-dom";
import { Drawer, Rail, SkipLink, TopBar } from "../../components/shell";
import { HOME, footer, groups, placeOf } from "../../components/admin/navigation";
import { Placeholder } from "../../components/system";
import { useAuthStore } from "../../store/AuthStore";
import useTheme from "../company_dashboard/hooks/useTheme";
import { MonitoringBadge, MonitoringProvider } from "./MLSignals";

export default function AdminLayout() {
  const [open, setOpen] = useState(false);
  const menuRef = useRef<HTMLButtonElement>(null);
  const { pathname } = useLocation();
  const { theme, setTheme } = useTheme();
  const name = useAuthStore(state => state.name);
  const dark = theme === "dark";

  // A rotated tablet must not keep the drawer open over the fixed sidebar.
  useEffect(() => {
    const wide = window.matchMedia("(min-width: 768px)");
    const close = () => { if (wide.matches) setOpen(false); };
    wide.addEventListener("change", close);
    return () => wide.removeEventListener("change", close);
  }, []);

  const rail = (onOpen?: () => void) => <Rail label="Administration" home={HOME} groups={groups} footer={footer} onOpen={onOpen} />;
  return <MonitoringProvider><div className="rc-app flex h-dvh bg-canvas text-ink">
    <SkipLink />
    <aside className="hidden w-60 shrink-0 border-r border-line md:block">{rail()}</aside>
    <Drawer open={open} setOpen={setOpen} menuRef={menuRef}>{rail(() => setOpen(false))}</Drawer>
    <div className="flex min-w-0 flex-1 flex-col">
      <TopBar place={placeOf(pathname)} dark={dark} toggle={() => setTheme(dark ? "light" : "dark")} menuOpen={open} onMenu={() => setOpen(true)} menuRef={menuRef}
        className="relative" profile={{ path: "/admin/settings", label: "My profile", name, note: "Administrator" }}><MonitoringBadge /></TopBar>
      {/* The key starts every page at its top. */}
      <main key={pathname} id="content" tabIndex={-1} className="rc-page relative min-h-0 flex-1 overflow-y-auto p-4 outline-none sm:p-6 lg:p-10">
        <div className={pathname.replace(/\/+$/, "") === HOME ? undefined : "mx-auto max-w-7xl"}><Suspense fallback={<Placeholder className="h-64" />}><Outlet /></Suspense></div>
      </main>
    </div>
  </div></MonitoringProvider>;
}
