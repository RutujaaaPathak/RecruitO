import type { ReactNode, RefObject } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { Dialog } from "radix-ui";
import { ChevronRight, LogOut, Menu, Moon, Sun, X, type LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import { sweep } from "../../lib/sweep";
import { useAuthStore } from "../../store/AuthStore";
import Logo from "../Logo";
import NotificationsBell from "../NotificationsBell";
import { Initials } from "../system";

/* The frame around every signed-in page. Candidates and companies give it their own entries. */
export type NavLinkItem = { name: string; path: string; icon: LucideIcon };
export type NavGroup = { label: string | null; items: NavLinkItem[] };

const row = "rc-focus group flex h-10 w-full items-center gap-2.5 rounded-lg px-2.5 text-sm transition-colors md:h-8";
const quiet = "text-soft hover:bg-sunken hover:text-ink";
export const square = "rc-focus grid size-10 place-items-center rounded-lg text-soft transition-colors hover:bg-sunken hover:text-ink md:size-9";

/** The same content stands beside the page on wide screens and in the drawer on phones. */
export function Rail({ label, home, groups, footer, onOpen }: { label: string; home: string; groups: NavGroup[]; footer: NavLinkItem[]; onOpen?: () => void }) {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const logout = useAuthStore(state => state.logout);
  const here = pathname.replace(/\/+$/, "");
  const item = ({ name, path, icon: Icon }: NavLinkItem) => {
    const active = here === path || path !== home && here.startsWith(path + "/");
    return <li key={path}><Link to={path} onClick={onOpen} aria-current={active ? "page" : undefined} className={cn(row, active ? "bg-brand-tint font-medium text-brand-ink" : quiet)}>
      <Icon size={16} strokeWidth={1.75} aria-hidden className="shrink-0" />{name}
      {active && <span aria-hidden className="ml-auto size-1.5 shrink-0 rounded-full bg-sun" />}
    </Link></li>;
  };
  return <div className="flex h-full flex-col bg-rail text-ink">
    <div className="flex h-14 shrink-0 items-center px-5">
      <Link to={home} onClick={onOpen} aria-label="RecruitO home" className="rc-focus flex items-center gap-2 rounded-md">
        <Logo />
      </Link>
    </div>
    <nav aria-label={label} className="min-h-0 flex-1 space-y-5 overflow-y-auto px-3 pb-4 pt-2 [scrollbar-width:thin]">
      {groups.map(group => <div key={group.label ?? "home"}>
        {group.label && <p className="px-2.5 pb-1.5 text-xs font-medium text-faint">{group.label}</p>}
        <ul className="space-y-0.5">{group.items.map(item)}</ul>
      </div>)}
    </nav>
    <ul className="shrink-0 space-y-0.5 border-t border-line p-3">
      {footer.map(item)}
      <li><button type="button" className={cn(row, quiet)} onClick={() => { logout(); navigate("/signin"); }}>
        <LogOut size={16} strokeWidth={1.75} aria-hidden className="shrink-0" />Logout
      </button></li>
    </ul>
  </div>;
}

export function Drawer({ open, setOpen, menuRef, children }: { open: boolean; setOpen: (open: boolean) => void; menuRef: RefObject<HTMLButtonElement>; children: ReactNode }) {
  return <Dialog.Root open={open} onOpenChange={setOpen}>
    <Dialog.Portal>
      <Dialog.Overlay className="fixed inset-0 z-40 bg-black/50" />
      <Dialog.Content aria-describedby={undefined} onCloseAutoFocus={e => { e.preventDefault(); menuRef.current?.focus(); }}
        className="rc-app rc-drawer fixed inset-y-0 left-0 z-50 w-72 max-w-[85vw] border-r border-line outline-none">
        <Dialog.Title className="sr-only">Navigation</Dialog.Title>
        {children}
        <Dialog.Close aria-label="Close navigation" className="rc-focus absolute right-2 top-2 grid size-10 place-items-center rounded-lg text-soft hover:bg-sunken hover:text-ink"><X size={18} aria-hidden /></Dialog.Close>
      </Dialog.Content>
    </Dialog.Portal>
  </Dialog.Root>;
}

export const SkipLink = () => <a href="#content" className="sr-only rounded-lg bg-brand px-4 py-2 text-sm text-on-brand focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50">Skip to content</a>;

type BarProps = {
  place: { group: string | null; name: string };
  dark: boolean; toggle: () => void; error?: string;
  menuOpen: boolean; onMenu: () => void; menuRef: RefObject<HTMLButtonElement>;
  profile: { path: string; label: string; name: string | null; note?: string };
  className?: string;
  /** Something the area watches, shown before the theme switch. */
  children?: ReactNode;
};
export function TopBar({ children, place, dark, toggle, error, menuOpen, onMenu, menuRef, profile, className }: BarProps) {
  const theme = dark ? "Use light theme" : "Use dark theme";
  return <header className={cn("z-30 flex h-14 shrink-0 items-center gap-1 border-b border-line bg-canvas px-2 text-ink sm:px-6", className)}>
    <button ref={menuRef} type="button" aria-label="Open navigation" aria-expanded={menuOpen} onClick={onMenu} className={square + " md:hidden"}>
      <Menu size={20} strokeWidth={1.75} aria-hidden />
    </button>
    {/* Where you are. The page itself has the heading. */}
    <p className="flex min-w-0 flex-1 items-center gap-1.5 text-sm">
      {place.group && <span className="hidden text-faint sm:inline">{place.group}</span>}
      {place.group && <ChevronRight size={14} aria-hidden className="hidden shrink-0 text-faint sm:block" />}
      <span className="truncate font-medium">{place.name}</span>
    </p>
    {error && <p role="alert" className="hidden text-xs text-bad sm:block">{error}</p>}
    {children}
    <button type="button" onClick={e => sweep(e.currentTarget, toggle)} aria-label={theme} title={theme} className={square}>
      {dark ? <Sun size={18} strokeWidth={1.75} aria-hidden /> : <Moon size={18} strokeWidth={1.75} aria-hidden />}
    </button>
    <NotificationsBell buttonClassName={square + " !p-0 [&>span]:right-0 [&>span]:top-0 [&>span]:bg-[#c4263d]"} panelClassName="rounded-xl border-line-strong bg-surface shadow-lg max-w-[calc(100vw-1rem)] max-sm:-right-12" />
    <Link to={profile.path} aria-label={profile.label} title={profile.label} className={cn("rc-focus ml-1 flex items-center gap-2.5 rounded-full p-1", profile.note !== undefined && "transition-colors hover:bg-sunken lg:rounded-lg lg:pl-2.5")}>
      {profile.note !== undefined && <span className="hidden max-w-48 text-right lg:block">
        <span className="block truncate text-sm font-medium leading-tight">{profile.name}</span>
        {profile.note && <span className="block truncate text-xs text-faint">{profile.note}</span>}
      </span>}
      <Initials name={profile.name} />
    </Link>
  </header>;
}
