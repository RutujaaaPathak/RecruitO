import { ReactNode, useState } from "react";
import Sidebar from "./Sidebar";
import Navbar from "./Navbar";

export default function CompanyLayout({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="flex h-screen bg-gray-100 dark:bg-gray-950">
      {open && <button aria-label="Close navigation" className="fixed inset-0 bg-black/50 z-40 md:hidden" onClick={() => setOpen(false)} />}
      <aside className={open ? "fixed inset-y-0 left-0 z-50 md:static overflow-y-auto" : "hidden md:block overflow-y-auto"}>
        <Sidebar />
      </aside>

      <div className="flex flex-col flex-1 min-w-0">
        <Navbar onMenu={() => setOpen(!open)} open={open} />
        <main className="p-4 sm:p-6 overflow-y-auto flex-1 min-h-0">
          {children}
        </main>
      </div>
    </div>
  );
}
