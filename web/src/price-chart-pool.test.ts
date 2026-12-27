import { describe, expect, it } from "vitest";
import { abovePrice, plot, priceChart, type ChartPlayer } from "./price-chart";

const player = (id: string, salary: number, published: number, projection = published): ChartPlayer =>
  ({ id, salary, published, projection, position: "PG" });
/** Players at exactly five points per $1K, each $500 dearer than the last, so their line passes through all of them. */
const core = (count: number) => Array.from({ length: count }, (_, i) => player(`core${i}`, 4000 + 500 * (i % 12), 20 + 2.5 * (i % 12)));
const many = (count: number, id: string, salary: number, published: number) => Array.from({ length: count }, (_, i) => player(`${id}${i}`, salary, published));
const NONE: ReadonlySet<string> = new Set();
const ids = (players: ChartPlayer[], lineup = NONE) => priceChart(players, lineup, false)!.dots.map((dot) => dot.id);
const over = (chart: ReturnType<typeof priceChart>, id: string) => chart!.dots.find((dot) => dot.id === id)?.over;

describe("the price chart's relevant players", () => {
  it("takes the rate from the 50 highest projected, and keeps those at half of it or better", () => {
    // The 50 average 5 points per $1K. Across everyone the rate would be 3.5, which would let "below" in.
    const players = [...many(20, "a", 8000, 40), ...many(20, "b", 9000, 45), ...many(10, "c", 10000, 50),
      ...many(100, "scrub", 3000, 3), player("half", 4000, 10), player("below", 5000, 10)];

    expect(ids(players)).toHaveLength(51);
    expect(ids(players)).toContain("half");
    expect(ids(players)).not.toContain("below");
  });

  it("takes the rate from all of a smaller pool", () => {
    // 525 points over $185K is 2.84 per $1K, so 1.6 is enough; the ten best alone would ask for 2.5.
    const players = [...core(10), ...many(10, "scrub", 9625, 10), player("modest", 5000, 8)];

    expect(ids(players)).toContain("modest");
    expect(ids(players)).not.toContain("scrub0");
  });

  it("fits the lines and sets the scale from them alone, and spans the salaries drawn", () => {
    const chart = priceChart([...core(12), ...many(30, "scrub", 3000, 1)], NONE, false)!;

    expect(chart.dots).toHaveLength(12);
    for (const dot of chart.dots) expect(dot.over).toBeCloseTo(0);
    expect([chart.over, chart.under]).toEqual([expect.closeTo(0), expect.closeTo(0)]);
    expect([chart.low, chart.high]).toEqual([4000, 9500]);
  });
});

describe("the price chart's other dots", () => {
  it("draws a player below the cutoff who is in the lineup, locked, or edited up to it", () => {
    const pool = [...core(12), player("held", 3000, 1), { ...player("locked", 3000, 1), locked: true },
      player("raised", 3000, 1, 12), player("nearly", 3000, 1, 4), player("out", 3000, 1)];

    expect(ids(pool, new Set(["held"])).filter((id) => !id.startsWith("core"))).toEqual(["held", "locked", "raised"]);
  });

  it("keeps the line and scale still and clamps them inside, with the salary axis reaching them", () => {
    const alone = priceChart(core(12), NONE, false)!;
    const chart = priceChart([...core(12), player("held", 3000, 1), player("dear", 12000, 1)], new Set(["held", "dear"]), false)!;

    expect([chart.over, chart.under]).toEqual([alone.over, alone.under]);
    expect([chart.low, chart.high]).toEqual([3000, 12000]);
    const { points } = plot(chart, 360, "small");
    for (const id of ["held", "dear"]) expect(points.find((point) => point.id === id)!.y).toBe(79);
  });

  it("says whether anyone was left out", () => {
    expect(priceChart(core(12), NONE, false)!.leftOut).toBe(false);
    expect(priceChart([...core(12), player("out", 3000, 1)], NONE, false)!.leftOut).toBe(true);
    expect(priceChart([...core(12), player("held", 3000, 1)], new Set(["held"]), false)!.leftOut).toBe(false);
  });
});

describe("the price chart's small pools", () => {
  const scrubs = [...many(4, "scrub", 3000, 1), player("zero", 3000, 0)];

  it("uses everyone above zero with fewer than 10 relevant players, and only those with 10", () => {
    const nine = priceChart([...core(9), ...scrubs], NONE, false)!;

    expect(nine.dots).toHaveLength(13);
    expect(over(nine, "core0")).not.toBeCloseTo(0);
    expect(ids([...core(10), ...scrubs])).toHaveLength(10);
  });

  it("counts the three salaries on the players it fits", () => {
    expect(priceChart([...many(10, "same", 5000, 25), player("x", 3000, 1), player("y", 4000, 1)], NONE, false)).toBeNull();
  });

  it("gives a position with under three salaries among its relevant players the pool's line", () => {
    const tight = (id: string, salary: number, published: number) => ({ ...player(id, salary, published), position: "TE" });
    // Three tight end salaries, but only two once the cheapest is left out.
    const players = [...core(12), tight("t1", 5000, 40), tight("t2", 6000, 45), tight("t3", 3000, 1)];

    expect(over(priceChart(players, NONE, true), "t1")).toBeCloseTo(over(priceChart(players, NONE, false), "t1")!);
  });

  it("copes with an empty pool and one nobody projects", () => {
    expect(priceChart([], NONE, false)).toBeNull();
    expect(priceChart(many(20, "zero", 3000, 0), NONE, false)).toBeNull();
  });
});

describe("the difference from price", () => {
  it("is still known for a player with no dot, so the Players page can sort by it", () => {
    const above = abovePrice([...core(12), player("out", 4000, 2)], NONE, false);

    expect(above.get("out")).toBeCloseTo(-18);
  });
});
