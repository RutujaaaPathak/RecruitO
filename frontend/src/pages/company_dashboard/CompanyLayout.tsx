import { ReactNode, useEffect, useRef, useState } from "react";
import { Drawer, SkipLink } from "../../components/shell";
import Sidebar from "./Sidebar";
import Navbar from "./Navbar";

/* Every company page stands in this frame and scrolls inside `main`. */
export default function CompanyLayout({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const menuRef = useRef<HTMLButtonElement>(null);

  // A rotated tablet must not keep the drawer open over the fixed sidebar.
  useEffect(() => {
    const wide = window.matchMedia("(min-width: 768px)");
    const close = () => { if (wide.matches) setOpen(false); };
    wide.addEventListener("change", close);
    return () => wide.removeEventListener("change", close);
  }, []);

  return (
    <div className="rc-app flex h-dvh bg-canvas text-ink">
      <SkipLink />
      <aside className="hidden w-60 shrink-0 border-r border-line md:block"><Sidebar /></aside>
      <Drawer open={open} setOpen={setOpen} menuRef={menuRef}><Sidebar onOpen={() => setOpen(false)} /></Drawer>

      <div className="flex min-w-0 flex-1 flex-col">
        <div className="relative z-30 shrink-0"><Navbar menuRef={menuRef} menuOpen={open} onMenu={() => setOpen(true)} /></div>
        <main id="content" tabIndex={-1} className="rc-page relative min-h-0 flex-1 overflow-y-auto p-4 outline-none sm:p-6 lg:p-10">
          {children}
        </main>
      </div>
    </div>
  );
}
