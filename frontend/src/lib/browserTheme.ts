import { useLayoutEffect, useState } from "react";

export type Theme = "light" | "dark";

/** The theme kept in this browser. Without a choice the pages follow the system. */
export function savedTheme(): Theme {
  try {
    const saved = localStorage.getItem("theme");
    if (saved === "light" || saved === "dark") return saved;
    // The landing page used to store an object here, which the dashboards could not read.
    const old = saved && (JSON.parse(saved) as { state?: { theme?: unknown } })?.state?.theme;
    if (old === "light" || old === "dark") return old;
  } catch { /* No storage, or not readable: follow the system. */ }
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

/** The theme of the public pages. Only a press on the switch is stored. */
export function usePublicTheme() {
  const [theme, setTheme] = useState(savedTheme);
  // Before the first paint, so that a page does not flash in the other theme.
  useLayoutEffect(() => { document.documentElement.classList.toggle("dark", theme === "dark"); }, [theme]);
  const toggle = () => {
    const next: Theme = theme === "dark" ? "light" : "dark";
    try { localStorage.setItem("theme", next); } catch { /* The page still changes. */ }
    setTheme(next);
  };
  return { dark: theme === "dark", toggle };
}
