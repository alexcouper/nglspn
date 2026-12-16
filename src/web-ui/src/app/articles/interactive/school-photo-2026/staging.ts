import type { CastMember, Snapshot } from "./snapshot";

// Two stagings of the same photo, both in design units: a 16:9 landscape for
// wide screens and a tall portrait for phones, where 88 figures across one
// stage would be too small to see or tap. Both are computed here and handed to
// CSS as custom properties; a container query picks one, so the server render
// and the client agree and no measurement happens before paint.

export type Format = "landscape" | "portrait";

export interface Placement {
  x: number; // centre of the figure
  feet: number; // where the legs meet the riser
  size: number; // tile edge
  z: number;
}

export interface Riser {
  left: number;
  top: number;
  width: number;
  height: number;
  z: number;
}

export interface Staging {
  width: number;
  height: number;
  floorTop: number;
  floorZ: number;
  risers: Riser[];
  // Indices into the cast, one array per row from the back of the stage.
  rows: number[][];
  placements: Placement[];
}

export const LANDSCAPE_WIDTH = 1600;
export const PORTRAIT_WIDTH = 400;

export function legHeight(size: number) {
  return Math.round(size * 0.26);
}

// The order everything uses: rendering, Tab, arrow keys, next/previous. The
// back rows read in posting order, then the front row of winners in the order
// their competitions were decided.
export function castOrder(snapshot: Snapshot): CastMember[] {
  const order = new Map(snapshot.competitions.map((c, i) => [c.slug, i]));
  const rest = snapshot.projects.filter((p) => !p.won);
  const winners = snapshot.projects
    .filter((p) => p.won)
    .sort((a, b) => order.get(a.won!)! - order.get(b.won!)!);
  return [...rest, ...winners];
}

interface RowSpec {
  count: number;
  size: number;
  feet: number;
  spread: number; // spacing as a multiple of tile size
  maxSpan: number;
  riser: boolean;
}

function stage(width: number, height: number, floorTop: number, specs: RowSpec[]): Staging {
  const rows: number[][] = [];
  const placements: Placement[] = [];
  const risers: Riser[] = [];
  const floorZ = specs.filter((s) => s.riser).length * 10 + 5;
  let next = 0;
  specs.forEach((spec, r) => {
    const span = Math.min(spec.maxSpan, (spec.count - 1) * spec.size * spec.spread);
    const step = spec.count > 1 ? span / (spec.count - 1) : 0;
    const x0 = width / 2 - span / 2;
    const z = spec.riser ? r * 10 : floorZ + 5;
    if (spec.riser) {
      risers.push({
        left: x0 - spec.size * 0.9,
        top: spec.feet,
        width: span + spec.size * 1.8,
        height: floorTop - spec.feet,
        z,
      });
    }
    const row: number[] = [];
    for (let i = 0; i < spec.count; i++) {
      row.push(next);
      placements[next++] = { x: x0 + i * step, feet: spec.feet + 2, size: spec.size, z: z + 1 };
    }
    rows.push(row);
  });
  return { width, height, floorTop, floorZ, risers, rows, placements };
}

function split(total: number, rows: number) {
  const base = Math.floor(total / rows);
  const extra = total % rows;
  // Back rows take the extra figures: they are smaller, so they fit more.
  return Array.from({ length: rows }, (_, r) => base + (r < extra ? 1 : 0));
}

export function landscapeStaging(cast: CastMember[]): Staging {
  const winners = cast.filter((p) => p.won).length;
  const counts = split(cast.length - winners, 4);
  const sizes = [52, 56, 60, 64];
  const feet = [330, 443, 556, 669];
  return stage(LANDSCAPE_WIDTH, 900, 735, [
    ...counts.map((count, r) => ({
      count,
      size: sizes[r],
      feet: feet[r],
      spread: 1.14,
      maxSpan: 1150,
      riser: true,
    })),
    { count: winners, size: 76, feet: 812, spread: 2, maxSpan: 1130, riser: false },
  ]);
}

export function portraitStaging(cast: CastMember[]): Staging {
  const winners = cast.filter((p) => p.won).length;
  const counts = split(cast.length - winners, 10);
  const specs: RowSpec[] = [];
  let feet = 214;
  counts.forEach((count, r) => {
    const size = 34 + r;
    if (r > 0) feet += size + legHeight(size) + 13;
    specs.push({ count, size, feet, spread: 1.24, maxSpan: 300, riser: true });
  });
  const floorTop = feet + 34;
  const perRow = 4;
  const size = 62;
  const winnerRows = Math.ceil(winners / perRow);
  let front = floorTop + 22 + size + legHeight(size);
  for (let r = 0; r < winnerRows; r++) {
    const count = Math.min(perRow, winners - r * perRow);
    specs.push({ count, size, feet: front, spread: 1.38, maxSpan: 270, riser: false });
    front += size + legHeight(size) + 46;
  }
  const height = front - (size + legHeight(size) + 46) + 52;
  return stage(PORTRAIT_WIDTH, height, floorTop, specs);
}

// --- per-project, deterministic looks -------------------------------------

function hash(text: string, seed = 0) {
  let h = 2166136261 ^ seed;
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

export const TILE_COLOURS = [
  "#2f6fde",
  "#16a37a",
  "#e0663a",
  "#8b5cf6",
  "#d9467a",
  "#0e8fa8",
  "#b8860b",
  "#4b5563",
];

export function tileColour(slug: string) {
  return TILE_COLOURS[hash(slug) % TILE_COLOURS.length];
}

// Nobody stands perfectly straight for a class photo.
export function tilt(slug: string) {
  return (((hash(slug, 7) % 1000) / 1000 - 0.5) * 6).toFixed(2);
}

// Breaks a title so domain names wrap at their dots and dashes, and picks a
// font size (as a fraction of the tile) that fits the longest word.
export function textTile(title: string) {
  const words = title.replace(/([.\-])/g, "$1 ").split(/\s+/).filter(Boolean);
  const longest = Math.max(...words.map((w) => w.length));
  const scale = Math.min(0.26, 0.88 / (longest * 0.58), 0.9 / Math.sqrt(title.length * 0.9));
  const text = title.replace(/([.\-])/g, "$1​");
  return { text, scale: Number(scale.toFixed(4)) };
}
