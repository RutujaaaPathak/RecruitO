import type { RefObject } from "react";
import { useLocation } from "react-router-dom";
import { useAccountTheme } from "../../lib/theme";
import { useAuthStore } from "../../store/AuthStore";
import { TopBar } from "../shell";
import { placeOf } from "./navigation";

export default function Navbar(menu: { menuOpen: boolean; onMenu: () => void; menuRef: RefObject<HTMLButtonElement> }) {
  const place = placeOf(useLocation().pathname);
  const name = useAuthStore(state => state.name);
  return <TopBar {...menu} {...useAccountTheme()} place={place} className="sticky top-0 lg:px-10"
    profile={{ path: "/dashboard/profile", label: "Your profile", name }} />;
}
