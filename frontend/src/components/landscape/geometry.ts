/* The shape of the landscape in pixels, for the width it has. Nothing here is random, so it never jumps. */
export type Place = { x: number; y: number };

export function shape(width: number, limit: number) {
  const phone = width < 640, height = phone ? 600 : width < 1000 ? 590 : 520;
  const pad = width < 640 ? 16 : width < 960 ? 24 : 40;
  const inner = Math.min(width - 2 * pad, limit), left = (width - inner) / 2;
  const across = phone ? [0.11, 0.37, 0.63, 0.89] : [0.07, 0.34, 0.61, 0.88];
  const up = phone ? [0.75, 0.705, 0.65, 0.58] : [0.72, 0.63, 0.5, 0.36];
  const camps: Place[] = across.map((x, i) => ({ x: left + x * inner, y: up[i] * height }));

  // Level at every camp and rising between them.
  const marks = [{ x: -80, y: camps[0].y + 26 }, ...camps, { x: width + 80, y: camps[3].y + 44 }];
  const ridge = (x: number) => {
    const i = Math.max(0, Math.min(marks.length - 2, marks.findIndex(m => m.x > x) - 1));
    const a = marks[i], b = marks[i + 1], t = Math.max(0, Math.min(1, (x - a.x) / (b.x - a.x)));
    return a.y + (b.y - a.y) * (1 - Math.cos(Math.PI * t)) / 2;
  };
  const wave = (x: number, long: number, shift: number) => Math.sin(x / long + shift);
  const mid = (x: number) => ridge(x) - (phone ? 26 : 38) + 20 * wave(x, 120, 1) + 9 * wave(x, 47, 0.4);
  const far = (x: number) => {
    const peak = (size: number, shift: number) => { const t = ((x + shift) % size) / size; return 1 - Math.abs(2 * t - 1); };
    return ridge(x) - (phone ? 30 : 48) - (phone ? 52 : 96) * peak(330, 190) - 34 * peak(140, 60);
  };
  const line = (f: (x: number) => number, step = 10) => {
    let d = "";
    for (let x = -40; x <= width + 40; x += step) d += `${d ? "L" : "M"}${x},${f(x).toFixed(1)}`;
    return d;
  };
  const fill = (f: (x: number) => number, step?: number) => `${line(f, step)}L${width + 40},${height + 60}L-40,${height + 60}Z`;
  const trail = (to: number) => {
    let d = `M-40,${ridge(-40).toFixed(1)}`;
    for (let x = -30; x < camps[to].x; x += 8) d += `L${x},${ridge(x).toFixed(1)}`;
    return `${d}L${camps[to].x},${camps[to].y}`;
  };
  // The sun rises from the lowest saddle of the far mountains, right of the words, so it is never hidden.
  const r = phone ? 30 : 46;
  let saddle = left + inner * 0.6;
  for (let x = saddle; x < left + inner * 0.86; x += 6) if (far(x) > far(saddle)) saddle = x;
  const sun = { x: saddle, y: far(saddle) - r * 1.15, r };
  return { sun, phone, width, height, left, inner, camps, ridge, mid, line, fill, trail, paths: { far: fill(far, 7), mid: fill(mid), front: fill(ridge) } };
}
export type Shape = ReturnType<typeof shape>;

/** Trees stand between the camps, where neither lights nor numbers are. */
export function trees({ width, camps, ridge, mid, phone }: Shape) {
  const out: { x: number; y: number; size: number; front: boolean }[] = [];
  for (let i = 0; i * 23 < width + 40; i++) {
    const n = Math.abs(Math.sin(i * 12.9898) * 43758.5453) % 1, x = i * 23 + n * 14;
    const near = Math.min(...camps.map(c => Math.abs(c.x - x)));
    if (n > 0.45) out.push({ x, y: mid(x) + 3, size: 10 + 12 * n, front: false });
    else if (near > (phone ? 46 : 84) && n > 0.12) out.push({ x, y: ridge(x) + 3, size: (phone ? 13 : 18) + 26 * n, front: true });
  }
  return out;
}

const UNITS = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000];
/** How many records one light stands for, so that no camp is overcrowded. */
export const unitFor = (counts: number[], most: number) => UNITS.find(u => Math.max(0, ...counts) / u <= most) ?? Math.ceil(Math.max(...counts) / most);
