import { useLayoutEffect, useState } from "react";
import { savedTheme, type Theme } from "../../../lib/browserTheme";

export type { Theme };

export default function useTheme() {
  const [theme, setTheme] = useState<Theme>(savedTheme);

  // Before the first paint, so that a page does not flash in the other theme.
  useLayoutEffect(() => {
    const root = document.documentElement;
    if (theme === "dark") {
      root.classList.add("dark");
    } else {
      root.classList.remove("dark");
    }
    localStorage.setItem("theme", theme);
  }, [theme]);

  return { theme, setTheme };
}
