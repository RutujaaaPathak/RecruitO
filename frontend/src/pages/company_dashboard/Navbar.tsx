import type { RefObject } from "react";
import { useLocation } from "react-router-dom";
import { TopBar } from "../../components/shell";
import { placeOf } from "../../components/company/navigation";
import { useAuthStore } from "../../store/AuthStore";
import { useAccess } from "./hiring/shared";
import useTheme from "./hooks/useTheme";

export default function Navbar(menu: { menuOpen: boolean; onMenu: () => void; menuRef: RefObject<HTMLButtonElement> }) {
  const { theme, setTheme } = useTheme();
  const { access } = useAccess();
  const name = useAuthStore((state) => state.name);
  const dark = theme === "dark";
  return <TopBar {...menu} dark={dark} toggle={() => setTheme(dark ? "light" : "dark")} place={placeOf(useLocation().pathname)}
    profile={{ path: "/company/profile", label: "Company profile", name: access?.company.name ?? name, note: access?.label ?? "" }} />;
}
