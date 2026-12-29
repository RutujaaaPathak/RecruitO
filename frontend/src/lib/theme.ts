import { useCallback, useLayoutEffect, useRef, useState, useSyncExternalStore } from "react";
import { api } from "./api";

/* The account stores the theme (`dark_mode` in /settings). The browser keeps a copy, only so that the
   first paint already has the right colors. */
const COPY = "recruito-dashboard-theme";
export const THEME_EVENT = "recruito:theme";

const root = () => document.documentElement;
const isDark = () => root().classList.contains("dark");

export function applyTheme(dark: boolean) {
  root().classList.toggle("dark", dark);
  try { localStorage.setItem(COPY, dark ? "dark" : "light"); } catch { /* Private mode: the account still knows it. */ }
}

function watch(changed: () => void) {
  const observer = new MutationObserver(changed);
  observer.observe(root(), { attributes: true, attributeFilter: ["class"] });
  return () => observer.disconnect();
}

/** The candidate theme: read from the account, changed in one click, saved in the account. */
export function useAccountTheme() {
  const dark = useSyncExternalStore(watch, isDark);
  const touched = useRef(false);
  const [error, setError] = useState("");

  useLayoutEffect(() => {
    let live = true;
    let copy: string | null = null;
    try { copy = localStorage.getItem(COPY); } catch { /* Use the default. */ }
    root().classList.toggle("dark", copy !== "light");
    api.get<{ preferences: { dark_mode: boolean } }>("/settings")
      .then(({ preferences }) => { if (live && !touched.current) applyTheme(preferences.dark_mode); })
      .catch(() => undefined);
    return () => { live = false; };
  }, []);

  const toggle = useCallback(async () => {
    const next = !isDark();
    const show = (value: boolean) => {
      applyTheme(value);
      window.dispatchEvent(new CustomEvent(THEME_EVENT, { detail: value }));
    };
    touched.current = true;
    setError("");
    show(next);
    try {
      await api.put("/settings", { dark_mode: next });
    } catch {
      show(!next);
      setError("The theme could not be saved. Try again.");
    }
  }, []);

  return { dark, toggle, error };
}
