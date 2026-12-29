import { useEffect, useRef, useState } from "react";
import { Outlet } from "react-router-dom";
import { Drawer, SkipLink } from "../../components/shell";
import Navbar from "../../components/candidate/Navbar";
import Sidebar from "../../components/candidate/Sidebar";

const WIDE = "(min-width: 768px)";

export default function DashboardLayout() {
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLButtonElement>(null);

  // A rotated tablet must not keep the drawer open over the fixed sidebar.
  useEffect(() => {
    const wide = window.matchMedia(WIDE);
    const close = () => { if (wide.matches) setMenuOpen(false); };
    wide.addEventListener("change", close);
    return () => wide.removeEventListener("change", close);
  }, []);

  return <div className="rc-app flex min-h-screen bg-canvas text-ink">
    <SkipLink />
    <aside className="sticky top-0 hidden h-screen w-60 shrink-0 border-r border-line md:block"><Sidebar /></aside>

    <Drawer open={menuOpen} setOpen={setMenuOpen} menuRef={menuRef}><Sidebar onOpen={() => setMenuOpen(false)} /></Drawer>

    <div className="flex min-w-0 flex-1 flex-col">
      <Navbar menuRef={menuRef} menuOpen={menuOpen} onMenu={() => setMenuOpen(true)} />
      <main id="content" tabIndex={-1} className="rc-page min-w-0 flex-1 p-4 outline-none sm:p-6 lg:p-10">
        <Outlet />
      </main>
    </div>
  </div>;
}
