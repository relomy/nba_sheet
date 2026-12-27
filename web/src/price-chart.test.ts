import { describe, expect, it } from "vitest";
import { nearest, plot, priceChart, type ChartPlayer } from "./price-chart";

const player = (id: string, salary: number, published: number, position = "PG", projection = published): ChartPlayer =>
  ({ id, salary, published, projection, position });
const NONE: ReadonlySet<string> = new Set();
/** The line through these is 0.00575 points a dollar less 3.5, so they sit 0.5 over, 1 under and 0.5 over it. */
const THREE = [player("a", 4000, 20), player("b", 6000, 30), player("c", 8000, 43)];
const over = (chart: ReturnType<typeof priceChart>) => Object.fromEntries(chart!.dots.map((dot) => [dot.id, Math.round(dot.over * 1000) / 1000]));

describe("the price chart's line", () => {
  it("measures each player against the least-squares line of published projection on salary", () => {
    const chart = priceChart(THREE, NONE, false);

    expect(over(chart)).toEqual({ a: 0.5, b: -1, c: 0.5 });
    expect([chart!.low, chart!.high]).toEqual([4000, 8000]);
  });

  it("leaves players with no published projection above zero out, unless the lineup has them", () => {
    const players = [...THREE, player("zero", 3000, 0), player("blank", 9000, NaN), player("held", 6000, 0)];

    const chart = priceChart(players, new Set(["held"]), false);

    // "held" is drawn but takes no part in the line or the scale.
    expect(over(chart)).toEqual({ a: 0.5, b: -1, c: 0.5, held: -31 });
    expect([chart!.low, chart!.high]).toEqual([4000, 8000]);
    expect(chart!.under).toBeCloseTo(1.05);
  });

  it("holds the line and the scale still while projections are edited", () => {
    const edited = [player("a", 4000, 20, "PG", 50), ...THREE.slice(1)];

    const chart = priceChart(edited, NONE, false);

    expect(over(chart)).toEqual({ a: 30.5, b: -1, c: 0.5 });
    expect([chart!.over, chart!.under]).toEqual([expect.closeTo(0.525), expect.closeTo(1.05)]);
  });

  it("fits a line per position, falling back to the pool's for a position with under three salaries", () => {
    const backs = [player("r1", 4000, 8, "RB"), player("r2", 5000, 10, "RB"), player("r3", 6000, 12, "RB")];
    const passers = [player("q1", 6000, 18, "QB"), player("q2", 7000, 21, "QB"), player("q3", 7000, 23, "QB")];

    const chart = priceChart([...backs, ...passers], NONE, true);

    const pooled = over(priceChart([...backs, ...passers], NONE, false));
    expect(over(chart)).toEqual({ r1: 0, r2: 0, r3: 0, q1: pooled.q1, q2: pooled.q2, q3: pooled.q3 });
    expect(pooled.q1).not.toBe(0);
  });

  it.each([
    ["an empty pool", []],
    ["a tiny pool", THREE.slice(0, 2)],
    ["a pool of one salary", [player("a", 4000, 10), player("b", 4000, 20), player("c", 4000, 30)]],
    ["a pool nobody projects", THREE.map((each) => ({ ...each, published: 0 }))],
  ])("draws no chart for %s", (_, players) => {
    expect(priceChart(players, new Set(["a"]), false)).toBeNull();
    expect(priceChart(players, new Set(["a"]), true)).toBeNull();
  });
});

describe("the price chart's places", () => {
  const at = (players: ChartPlayer[], id: string) => plot(priceChart(players, NONE, false)!, 360, "small").points.find((point) => point.id === id)!;

  it("runs from the cheapest salary to the dearest, with the line across it", () => {
    const { mid, height } = plot(priceChart(THREE, NONE, false)!, 360, "small");

    expect([at(THREE, "a").x, at(THREE, "c").x, height]).toEqual([16, 344, 100]);
    expect(at(THREE, "a").y).toBeLessThan(mid);
    expect(at(THREE, "b").y).toBeGreaterThan(mid);
  });

  it("clamps a far edit inside the chart", () => {
    const edit = (projection: number) => at([player("a", 4000, 20, "PG", projection), ...THREE.slice(1)], "a").y;

    expect(edit(900)).toBe(17);
    expect(edit(0)).toBe(79);
  });

  it("puts a player with no projection at all at nothing, not nowhere", () => {
    const chart = priceChart([...THREE, player("blank", 6000, NaN)], new Set(["blank"]), false);

    expect(over(chart).blank).toBe(-31);
  });

  it("stays finite when every player is exactly on the line", () => {
    const flat = [player("a", 4000, 20), player("b", 6000, 30), player("c", 8000, 40)];

    expect(plot(priceChart(flat, NONE, false)!, 360, "small").points.map((point) => Number.isFinite(point.y))).toEqual([true, true, true]);
  });

  it("is taller and more inset at the large size", () => {
    const { height, points } = plot(priceChart(THREE, NONE, false)!, 700, "large");

    expect([height, points[0].x, points[2].x]).toEqual([236, 26, 674]);
  });

  it("finds the nearest player, counting height for less, and a preferred one before any other", () => {
    const points = [{ id: "across", x: 30, y: 0 }, { id: "down", x: 0, y: 36 }];

    expect(nearest(points, 0, 0)).toBe("down");
    expect(nearest(points, 0, 0, new Set(["across"]))).toBe("across");
    expect(nearest(points, 0, 0, new Set())).toBe("down");
    expect(nearest([], 0, 0)).toBeUndefined();
  });
});
