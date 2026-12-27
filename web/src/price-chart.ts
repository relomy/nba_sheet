/** The price chart's maths: what a salary usually buys, and where each player sits against that. */
import type { Player } from "./model";

export type ChartPlayer = {
  id: string;
  position: string;
  salary: number;
  /** The projection as published, which alone decides the line and the scale. */
  published: number;
  /** The projection with the user's edit, which alone moves the player's dot. */
  projection: number;
  locked?: boolean;
};

export type PriceChart = {
  /** The cheapest and dearest salaries the chart runs between. */
  low: number;
  high: number;
  /** How many points the chart reaches above and below the line. */
  over: number;
  under: number;
  /** Who is drawn, and by how many points each beats what their salary usually buys. */
  dots: { id: string; salary: number; over: number }[];
  /** The same difference for everyone projected above zero, drawn or not. */
  above: ReadonlyMap<string, number>;
  /** Whether anyone in the pool has no dot. */
  leftOut: boolean;
};

type Line = (salary: number) => number;

const enoughSalaries = (players: ChartPlayer[]) => new Set(players.map((player) => player.salary)).size >= 3;

/** Least squares of published projection on salary. */
function fit(players: ChartPlayer[]): Line {
  const mean = (read: (player: ChartPlayer) => number) => players.reduce((sum, player) => sum + read(player), 0) / players.length;
  const [salary, points] = [mean((player) => player.salary), mean((player) => player.published)];
  let [product, square] = [0, 0];
  for (const player of players) {
    product += (player.salary - salary) * (player.published - points);
    square += (player.salary - salary) ** 2;
  }
  return (at) => points + (product / square) * (at - salary);
}

/** The pool as the chart reads it: the user's edits, and each player as published. */
export const chartPlayers = (players: Player[], source: ReadonlyMap<string, Player>): ChartPlayer[] => players.map((player) => ({
  id: player.id, position: player.positions[0] ?? "", salary: player.salary, projection: player.projection, locked: player.locked,
  published: source.get(player.id)?.projection ?? NaN,
}));

/** By how many points each player beats what their salary usually buys, as the chart measures it. */
export const abovePrice = (players: ChartPlayer[], lineup: ReadonlySet<string>, byPosition: boolean): ReadonlyMap<string, number> =>
  priceChart(players, lineup, byPosition)?.above ?? new Map();

/**
 * The players the lines are fitted to: those projected for at least half the points per $1K of the 50 highest projected,
 * or everyone above zero where fewer than 10 are.
 */
function relevant(players: ChartPlayer[]): { fitted: ChartPlayer[]; reaches: (salary: number, projection: number) => boolean } {
  const best = [...players].sort((a, b) => b.published - a.published).slice(0, 50);
  const rate = best.reduce((sum, player) => sum + player.published, 0) / best.reduce((sum, player) => sum + player.salary / 1000, 0);
  const reaches = (salary: number, projection: number) => projection > 0 && projection / (salary / 1000) >= rate / 2;
  const fitted = players.filter((player) => reaches(player.salary, player.published));
  return { fitted: fitted.length < 10 ? players.filter((player) => player.published > 0) : fitted, reaches };
}

/** Null when the pool has fewer than three different salaries to draw a line through. */
export function priceChart(players: ChartPlayer[], lineup: ReadonlySet<string>, byPosition: boolean): PriceChart | null {
  const listed = players.filter((player) => Number.isFinite(player.salary) && Number.isFinite(player.published));
  const { fitted: priced, reaches } = relevant(listed);
  if (!enoughSalaries(priced)) return null;
  const pooled = fit(priced);
  const lines = new Map<string, Line>();
  if (byPosition) {
    for (const position of new Set(priced.map((player) => player.position))) {
      const group = priced.filter((player) => player.position === position);
      if (enoughSalaries(group)) lines.set(position, fit(group));
    }
  }
  const expected = (player: ChartPlayer) => (lines.get(player.position) ?? pooled)(player.salary);
  const drawn = players.filter((player) => Number.isFinite(player.salary) && 
    (priced.includes(player) || lineup.has(player.id) || player.locked || reaches(player.salary, player.projection)));
  const salaries = drawn.map((player) => player.salary);
  const published = priced.map((player) => player.published - expected(player));
  const difference = (player: ChartPlayer) => (Number.isFinite(player.projection) ? player.projection : 0) - expected(player);
  const known = players.filter((player) => Number.isFinite(player.salary) && (player.published > 0 || lineup.has(player.id)));
  return {
    above: new Map(known.map((player) => [player.id, difference(player)])),
    leftOut: drawn.length < players.length,
    low: Math.min(...salaries),
    high: Math.max(...salaries),
    over: Math.max(0, ...published) * 1.05,
    under: Math.max(0, ...published.map((value) => -value)) * 1.05,
    dots: drawn.map((player) => ({ id: player.id, salary: player.salary, over: difference(player) })),
  };
}

/** The phone's chart, and the wide screen's. `top` and `bottom` bound the dots; the labels sit outside them. */
export const SIZES = {
  small: { height: 100, pad: 16, top: 21, bottom: 76, dot: 3.1, lineup: 5.6, ring: 9, above: 13 },
  large: { height: 236, pad: 26, top: 46, bottom: 202, dot: 4, lineup: 7, ring: 11, above: 24 },
};
export type ChartSize = keyof typeof SIZES;

export type Point = { id: string; x: number; y: number };

const between = (value: number, low: number, high: number) => Math.max(low, Math.min(high, value));

export function plot(chart: PriceChart, width: number, size: ChartSize): { height: number; mid: number; points: Point[] } {
  const { height, pad, top, bottom } = SIZES[size];
  // Every player on the line leaves no spread to scale by.
  const spread = chart.over + chart.under > 1e-6 ? chart.over + chart.under : 0;
  const mid = spread ? top + ((bottom - top) * chart.over) / spread : (top + bottom) / 2;
  const scale = (bottom - top) / (spread || 1);
  return {
    height,
    mid,
    points: chart.dots.map(({ id, salary, over }) => ({
      id,
      x: between(pad + ((salary - chart.low) / (chart.high - chart.low)) * (width - pad * 2), pad, width - pad),
      y: between(mid - over * scale, top - 4, bottom + 3),
    })),
  };
}

/** The player a touch names. Height counts for less than width, and any preferred player beats every other. */
export function nearest(points: Point[], x: number, y: number, preferred?: ReadonlySet<string>): string | undefined {
  let best: string | undefined;
  let distance = Infinity;
  for (const point of points) {
    const next = (point.x - x) ** 2 + ((point.y - y) * 0.75) ** 2 + (preferred && !preferred.has(point.id) ? 1e9 : 0);
    if (next < distance) [best, distance] = [point.id, next];
  }
  return best;
}
