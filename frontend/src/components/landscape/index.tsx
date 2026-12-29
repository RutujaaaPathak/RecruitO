import { useEffect, useLayoutEffect, useMemo, useRef, useState, type PointerEvent, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { shape, trees, unitFor } from "./geometry";

/* The dashboards open on a mountain trail. Its camps are the stages of hiring and every light is a real application. */
export type Light = { id: number; title: string; note: string; path: string };
export type Camp = { name: string; count: number; path: string; lights?: Light[] };

const still = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
let shown = false;   // The arrival plays once per visit, not each time the dashboard is opened.

export function dayPart(hour = new Date().getHours()) {
  return hour < 5 ? "night" : hour < 11 ? "morning" : hour < 16 ? "day" : hour < 21 ? "evening" : "night";
}
/** "Good night" is a farewell, so late hours say good evening. */
export const greeting = () => ({ morning: "Good morning", day: "Good afternoon", evening: "Good evening", night: "Good evening" })[dayPart()];

/** Counts up to its number. Screen readers only get the number itself. */
export function CountUp({ value }: { value: number }) {
  const [now, setNow] = useState(() => still() ? value : 0);
  useEffect(() => {
    if (still()) return setNow(value);
    const start = performance.now();
    let frame = requestAnimationFrame(function step(t) {
      const part = Math.min(1, Math.max(0, t - start) / 900);
      setNow(Math.round(value * (1 - (1 - part) ** 3)));
      if (part < 1) frame = requestAnimationFrame(step);
    });
    return () => cancelAnimationFrame(frame);
  }, [value]);
  return <><span aria-hidden>{now.toLocaleString()}</span><span className="sr-only">{value.toLocaleString()}</span></>;
}

const tree = (x: number, y: number, s: number) => `M${x},${y - s}l${s * 0.3},${s * 0.55}h${-s * 0.12}l${s * 0.2},${s * 0.45}h${-s * 0.76}l${s * 0.2},${-s * 0.45}h${-s * 0.12}Z`;

type Props = { title: string; text?: ReactNode; actions?: ReactNode; camps?: Camp[]; what: string; limit?: number; closed?: string; busy?: boolean };

export default function Landscape({ title, text, actions, camps, what, limit = 1152, closed, busy }: Props) {
  const navigate = useNavigate();
  const root = useRef<HTMLElement>(null);
  const [width, setWidth] = useState(0);
  const [intro] = useState(() => !shown && !still());
  const [tip, setTip] = useState<{ light: Light; x: number; y: number } | null>(null);
  const part = dayPart();

  useLayoutEffect(() => {
    const e = root.current!;
    const measure = () => setWidth(e.clientWidth);
    measure();
    const watch = new ResizeObserver(measure);
    watch.observe(e);
    return () => watch.disconnect();
  }, []);
  const land = useMemo(() => shape(width || 1200, limit), [width, limit]);
  const wood = useMemo(() => trees(land), [land]);

  const unit = unitFor(camps?.map(c => c.count) ?? [], land.phone ? 16 : 24);
  const furthest = camps ? camps.reduce((last, c, i) => c.count ? i : last, -1) : -1;
  const columns = land.phone ? 4 : 6, gap = land.phone ? 12 : 14;
  const newest = Math.max(-1, ...(camps?.flatMap(c => c.lights?.map(l => l.id) ?? []) ?? []));
  const dots = (camps ?? []).flatMap((camp, stage) => Array.from({ length: Math.ceil(camp.count / unit) }, (_, i) => {
    const rowSize = Math.min(columns, Math.ceil(camp.count / unit) - Math.floor(i / columns) * columns);
    const x = land.camps[stage].x + (i % columns - (rowSize - 1) / 2) * gap;
    return { stage, i, x, y: land.ridge(x) - 9 - Math.floor(i / columns) * gap, light: unit === 1 ? camp.lights?.[i] : undefined };
  }));

  const glow = dots.find(d => d.light?.id === newest);

  // Each light walks up the ridge from the first camp to its own.
  const group = useRef<SVGGElement>(null);
  const ready = !!camps && width > 0;
  useLayoutEffect(() => {
    if (!ready || !intro || shown) return;
    shown = true;
    const start = land.camps[0].x - 60;
    group.current?.querySelectorAll<SVGGElement>("[data-x]").forEach((e, n) => {
      const x = Number(e.dataset.x), y = Number(e.dataset.y), steps = 14;
      const frames = Array.from({ length: steps + 1 }, (_, k) => {
        const at = start + (x - start) * k / steps;
        return { transform: `translate(${at}px, ${k === steps ? y : land.ridge(at) - 9 - Math.abs(Math.sin(k * 1.6)) * 5}px)`, opacity: k ? 1 : 0 };
      });
      e.animate(frames, { duration: 700 + 420 * Number(e.dataset.stage), delay: 350 + 26 * (n % 40), easing: "cubic-bezier(0.35, 0, 0.2, 1)", fill: "backwards" });
    });
  }, [ready, intro, land]);

  const move = (e: PointerEvent) => {
    if (e.pointerType !== "mouse" || still()) return;
    const box = root.current!.getBoundingClientRect();
    root.current!.style.setProperty("--mx", String((e.clientX - box.left) / box.width - 0.5));
    root.current!.style.setProperty("--my", String((e.clientY - box.top) / box.height - 0.5));
  };
  const { height, sun } = land;

  return <section ref={root} aria-label={what} aria-busy={busy} data-part={part} data-intro={intro || undefined} onPointerMove={move}
    className="rc-scene relative isolate -mx-4 -mt-4 overflow-hidden sm:-mx-6 sm:-mt-6 lg:-mx-10 lg:-mt-10" style={{ height, background: "var(--sky-b)" }}>
    {width > 0 && <>
    <svg aria-hidden width={width} height={height} viewBox={`0 0 ${width} ${height}`} className="absolute inset-0">
      <defs>
        <linearGradient id="rc-sky" x1="0" y1="0" x2="0" y2="1">{["a", "b", "c"].map((c, i) => <stop key={c} offset={[0, 0.42, 0.78][i]} style={{ stopColor: `var(--sky-${c})` }} />)}</linearGradient>
        <linearGradient id="rc-front" x1="0" y1="0" x2="0" y2="1"><stop offset="0.45" style={{ stopColor: "var(--front)" }} /><stop offset="1" style={{ stopColor: "var(--front-b)" }} /></linearGradient>
        <radialGradient id="rc-halo"><stop offset="0.16" style={{ stopColor: "var(--halo)" }} stopOpacity="0.85" /><stop offset="1" style={{ stopColor: "var(--halo)" }} stopOpacity="0" /></radialGradient>
        <mask id="rc-crescent"><rect width={width} height={height} fill="#fff" /><circle cx={sun.x - sun.r * 0.42} cy={sun.y - sun.r * 0.24} r={sun.r * 0.84} fill="#000" /></mask>
      </defs>
      <rect width={width} height={height} fill="url(#rc-sky)" />
      <g className="rc-layer" style={{ ["--depth" as string]: -10 }}><g className="rc-up" style={{ ["--from" as string]: "150px" }}>
        <circle cx={sun.x} cy={sun.y} r={sun.r * 4.6} fill="url(#rc-halo)" className="dark:opacity-55" />
        <circle cx={sun.x} cy={sun.y} r={sun.r} style={{ fill: "var(--sun)" }} className="dark:opacity-0" />
        <circle cx={sun.x} cy={sun.y} r={sun.r} className="rc-moon" style={{ fill: "var(--sun)" }} mask="url(#rc-crescent)" />
      </g></g>
    </svg>
    {/* What moves all the time has a layer of its own, so the drawing is not painted again for every frame. */}
    {[0, 1, 2].map(n => <svg key={n} aria-hidden width={width} height={height * 0.5} className="rc-star absolute inset-x-0 top-0" style={{ animationDelay: `${-2.3 * n}s` }}>
      {Array.from({ length: Math.round(width / 66) }, (_, i) => {
        const a = Math.abs(Math.sin((3 * i + n) * 91.7) * 9731.3) % 1, b = Math.abs(Math.sin((3 * i + n) * 47.3) * 5417.9) % 1;
        const words = b * height * 0.5 < 260 && (land.phone || a * width < land.left + land.inner * 0.62);   // Faint behind the words.
        return <circle key={i} cx={a * width} cy={b * height * 0.5} r={0.6 + 1.1 * ((a * 7) % 1)} fill="#fff" opacity={words ? 0.2 : 0.45 + 0.5 * b} />;
      })}
    </svg>)}
    {(land.phone ? [[0.2, 0.47, 0.5], [0.9, 0.42, 0.42]] : [[0.93, 0.13, 0.75], [0.78, 0.09, 0.5]]).map(([x, y, s]) =>
      <svg key={x} aria-hidden viewBox="-72 -28 144 56" width={144 * s} height={56 * s} className="rc-cloud absolute" style={{ left: x * width - 72 * s, top: y * height - 28 * s, fill: "var(--cloud)" }} opacity="0.62">
        <path d="M-70,12a14,14 0 0 1 14,-14h18a24,24 0 0 1 45,-7a19,19 0 0 1 32,7h16a14,14 0 0 1 0,28h-111a14,14 0 0 1 -14,-14Z" />
      </svg>)}
    <svg aria-hidden width={width} height={height} viewBox={`0 0 ${width} ${height}`} className="absolute inset-0">
      <path className="rc-bird" fill="none" stroke="var(--said)" strokeWidth="1.6" strokeLinecap="round" opacity="0.55" transform={`translate(${land.left + land.inner * (land.phone ? 0.36 : 0.55)} ${height * (land.phone ? 0.44 : 0.2)})`} d="M0,0q6,-6 11,0q5,-6 11,0M30,14q5,-5 9,0q4,-5 9,0M-20,20q4,-4 7,0q3,-4 7,0" />
      <g className="rc-layer" style={{ ["--depth" as string]: -16 }}><path className="rc-up" d={land.paths.far} style={{ fill: "var(--far)", ["--from" as string]: "60px" }} /></g>
      <g className="rc-layer" style={{ ["--depth" as string]: -28 }}><g className="rc-up" style={{ ["--from" as string]: "90px" }}>
        <path d={land.paths.mid} style={{ fill: "var(--mid)" }} />
        <path d={wood.filter(t => !t.front).map(t => tree(t.x, t.y, t.size)).join("")} style={{ fill: "var(--tree)" }} />
      </g></g>
      <path d={wood.filter(t => t.front).map(t => tree(t.x, t.y, t.size)).join("")} style={{ fill: "var(--tree-front)" }} />
      <path d={land.paths.front} fill="url(#rc-front)" />
      {camps && <>
        <path d={land.trail(3)} fill="none" stroke="#fff" strokeOpacity="0.32" strokeWidth="2" strokeDasharray="2 7" strokeLinecap="round" />
        {furthest >= 0 && <path className="rc-lit" d={land.trail(furthest)} pathLength={1} strokeDasharray="1 1" fill="none" style={{ stroke: "var(--dot)" }} strokeWidth="3" strokeLinecap="round" />}
        <g ref={group}>{dots.map(({ stage, i, x, y, light }) =>
          <g key={`${stage}-${i}`} data-x={x} data-y={y} data-stage={stage} style={{ transform: `translate(${x}px, ${y}px)` }}
            onPointerEnter={light && (() => setTip({ light, x, y }))} onPointerLeave={() => setTip(null)} onClick={light && (() => navigate(light.path))} className={light && "cursor-pointer"}>
            <circle r={gap / 2 + 1} fill="transparent" />
            <circle className="rc-dot" r={land.phone ? 4.5 : 5.2} />
          </g>)}</g>
      </>}
    </svg>
    {glow && <span aria-hidden className="rc-ping absolute size-2.5 rounded-full bg-[var(--dot)] opacity-0" style={{ left: glow.x - 5, top: glow.y - 5 }} />}
    </>}

    <div className="rc-said relative" style={{ paddingLeft: land.left, paddingRight: land.left, paddingTop: land.phone ? 26 : 44 }}>
      <h1 className="max-w-[18ch] text-[34px] font-semibold leading-[1.06] tracking-[-0.02em] text-[var(--said)] [overflow-wrap:anywhere] sm:max-w-[60%] sm:text-[44px]">{title}</h1>
      {text && <p className="mt-2.5 max-w-[44ch] text-base text-[var(--said-soft)]">{text}</p>}
      {actions && <div className="mt-5 flex flex-wrap gap-2">{actions}</div>}
    </div>

    {camps && width > 0 && <ol className="absolute inset-0 pointer-events-none" aria-label={`${what} by stage`}>{camps.map((c, i) =>
      <li key={c.name} className="absolute w-24 -translate-x-1/2 text-center" style={{ left: land.camps[i].x, top: land.camps[i].y + 12 }}>
        <Link to={c.path} className="rc-hill group pointer-events-auto inline-block rounded-lg py-1 sm:px-2 text-white outline-none focus-visible:outline-2 focus-visible:outline-white">
          <span className="block font-display text-[28px] font-semibold leading-none tracking-[-0.03em] tabular-nums"><CountUp value={c.count} />{" "}</span>
          <span className="mt-1 block text-xs min-[360px]:text-[13px] text-white/85 underline-offset-4 group-hover:underline sm:text-sm">{c.name}</span>
        </Link>
      </li>)}</ol>}
    {(closed || camps && unit > 1) && <p className="rc-hill absolute text-xs text-white/80" style={{ right: land.left, bottom: 60, maxWidth: land.phone ? "11rem" : undefined, textAlign: "right" }}>
      {unit > 1 && <>One light is up to {unit.toLocaleString()}. </>}{closed}</p>}

    {tip && <div role="presentation" className="pointer-events-none absolute z-10 w-max max-w-64 rounded-lg border border-line-strong bg-surface px-3 py-2 text-sm text-ink shadow-lg"
      style={{ left: Math.max(136, Math.min(width - 136, tip.x)), top: tip.y - 16, transform: "translate(-50%, -100%)" }}>
      <span className="block font-medium">{tip.light.title}</span><span className="block text-soft">{tip.light.note}</span></div>}
  </section>;
}

/** Holds the content under the landscape and lies over its foot. */
export const Foot = ({ wide, children }: { wide?: boolean; children: ReactNode }) =>
  <div className={(wide ? "max-w-7xl" : "max-w-6xl") + " relative z-10 mx-auto -mt-10 space-y-6"}>{children}</div>;
