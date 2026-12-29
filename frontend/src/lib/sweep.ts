import { flushSync } from "react-dom";

type Moving = Document & { startViewTransition?: (change: () => void) => { ready: Promise<void> } };

/** Changes the theme inside a circle that opens from the pressed button. Browsers without view transitions change at once. */
export function sweep(from: HTMLElement, change: () => void) {
  const page = document as Moving;
  if (!page.startViewTransition || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return change();
  const box = from.getBoundingClientRect(), x = box.left + box.width / 2, y = box.top + box.height / 2;
  const far = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
  page.startViewTransition(() => flushSync(change)).ready.then(() => {
    document.documentElement.animate({ clipPath: [`circle(0 at ${x}px ${y}px)`, `circle(${far}px at ${x}px ${y}px)`] },
      { duration: 650, easing: "cubic-bezier(0.4, 0, 0.2, 1)", pseudoElement: "::view-transition-new(root)" });
  }).catch(() => undefined);
}
