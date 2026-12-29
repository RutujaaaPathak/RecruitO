import { cn } from "@/lib/utils";

/* Small charts in plain HTML. One quantity, one color. The figures are also a table for screen readers. */
export type Point = { label: string; full: string; value: number };

function Figures({ caption, points }: { caption: string; points: Point[] }) {
  return <table className="sr-only"><caption>{caption}</caption><tbody>{points.map(p => <tr key={p.full}><th scope="row">{p.full}</th><td>{p.value}</td></tr>)}</tbody></table>;
}

/** A round upper limit with whole steps, because people are counted. */
function scale(top: number) {
  const rough = Math.max(1, top / 4), size = 10 ** Math.floor(Math.log10(rough));
  const step = Math.ceil([1, 2, 5, 10].map(n => n * size).find(n => n >= rough) ?? rough);
  return Array.from({ length: Math.max(1, Math.ceil(top / step)) + 1 }, (_, i) => i * step);
}

/** Counts over time. `every` thins out the labels under the axis. */
export function Columns({ points, caption, unit, every = 1 }: { points: Point[]; caption: string; unit: (n: number) => string; every?: number }) {
  const ticks = scale(Math.max(...points.map(p => p.value), 1)), top = ticks[ticks.length - 1];
  return <figure className="relative m-0">
    <Figures caption={caption} points={points} />
    <div aria-hidden className="pl-8">
      <div className="relative h-52">
        {ticks.map(t => <div key={t} className={cn("absolute inset-x-0 border-t", t ? "border-line" : "border-line-strong")} style={{ bottom: `${100 * t / top}%` }}>
          <span className="absolute -left-8 -top-2 w-6 text-right text-xs leading-4 text-faint tabular-nums">{t >= 10000 ? `${t / 1000}k` : t}</span>
        </div>)}
        <div className="absolute inset-0 flex">{points.map((p, i) => <div key={p.full} className="group relative flex min-w-0 flex-1 items-end justify-center px-px">
          <div className="absolute inset-0 rounded-sm transition-colors group-hover:bg-sunken/70" />
          <div className="rc-grow-y relative w-full max-w-6 rounded-t-[4px] bg-brand transition-colors group-hover:bg-brand-hover" style={{ height: `${100 * p.value / top}%`, animationDelay: `${i * 300 / points.length}ms` }} />
          <div className={cn("pointer-events-none absolute z-10 mb-1.5 hidden whitespace-nowrap rounded-lg border border-line-strong bg-surface px-2.5 py-1.5 text-xs shadow-lg group-hover:block",
            i < points.length / 3 ? "left-0" : i >= points.length * 2 / 3 ? "right-0" : "left-1/2 -translate-x-1/2")} style={{ bottom: `${Math.min(75, 100 * p.value / top)}%` }}>
            <span className="block font-semibold text-ink">{unit(p.value)}</span><span className="text-soft">{p.full}</span>
          </div>
        </div>)}</div>
      </div>
      <div className="mt-2 flex h-4">{points.map((p, i) => <span key={p.full} className="relative min-w-0 flex-1">
        {(points.length - 1 - i) % every === 0 && <span className={cn("absolute whitespace-nowrap text-xs leading-4 text-faint", i === points.length - 1 && every > 1 ? "right-0" : i === 0 && every > 1 ? "left-0" : "left-1/2 -translate-x-1/2")}>{p.label}</span>}
      </span>)}</div>
    </div>
  </figure>;
}

/** Named counts side by side. The number stands beside its bar, so no axis is needed. */
export function Bars({ rows }: { rows: { id?: number; name: string; value: number }[] }) {
  const top = Math.max(1, ...rows.map(r => r.value));
  return <dl className="space-y-3.5">{rows.map(r => <div key={r.id ?? r.name}>
    <div className="flex justify-between gap-3 text-sm"><dt className="text-soft">{r.name}</dt><dd className="font-medium tabular-nums">{r.value.toLocaleString()}</dd></div>
    <div aria-hidden className="mt-1.5 h-2 rounded-full bg-sunken"><div className="rc-grow-x h-full rounded-full bg-brand" style={{ width: `${100 * r.value / top}%` }} /></div>
  </div>)}</dl>;
}
