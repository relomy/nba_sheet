import { describe, expect, it } from "vitest";
import { placeNames } from "./chart-names";

const at = (x: number, y: number, name: string) => ({ x, y, name });
type Placed = ReturnType<typeof placeNames>;
const overlapping = (placed: Placed) => placed.some((a, i) => placed.some((b, j) => i < j
  && a.box[0] < b.box[2] && b.box[0] < a.box[2] && a.box[1] < b.box[3] && b.box[1] < a.box[3]));

describe("names on the large chart", () => {
  it("puts a surname over its dot, without a suffix", () => {
    const [placed] = placeNames([at(200, 100, "Jaren Jackson Jr.")], 600, 236);

    expect(placed).toMatchObject({ text: "Jackson", x: 200, y: 87, anchor: "middle" });
    for (const [name, text] of [["Kenneth Walker III", "Walker"], ["Michael Pittman Sr", "Pittman"], ["Broncos", "Broncos"]]) {
      expect(placeNames([at(200, 100, name)], 600, 236)[0].text).toBe(text);
    }
  });

  it("never overlaps two names, however many players sit on one spot", () => {
    const crowd = Array.from({ length: 9 }, (_, index) => at(300 + index, 100 + (index % 3), `Player Number${index}`));

    const placed = placeNames(crowd, 600, 236);

    expect(placed.length).toBeGreaterThan(0);
    expect(overlapping(placed)).toBe(false);
  });

  it("counts a name as tall as the browser draws it", () => {
    // Baselines 13px apart would still overlap: the letters' line box is 15px.
    const placed = placeNames([at(200, 100, "Sam Alpha"), at(230, 113, "Sam Bravo")], 600, 236);

    expect(placed).toHaveLength(2);
    expect(Math.abs(placed[0].y - placed[1].y)).toBeGreaterThanOrEqual(15);
  });

  it("moves a name aside rather than cover another lineup dot", () => {
    const [first] = placeNames([at(200, 100, "Sam Alpha"), at(200, 88, "Sam Bravo")], 600, 236);

    expect(first).toMatchObject({ text: "Alpha", anchor: "start", x: 212 });
  });

  it("stays inside the chart and off its own words", () => {
    const edges = [at(26, 46, "Al Leftmost"), at(574, 42, "Al Rightmost"), at(480, 42, "Al Underwords"), at(300, 205, "Al Bottommost")];

    for (const { box } of placeNames(edges, 600, 236)) {
      expect(box[0]).toBeGreaterThan(4);
      expect(box[2]).toBeLessThan(596);
      // "Better than the price" top right, the salary scale along the bottom.
      expect(box[2] > 463 && box[1] < 28).toBe(false);
      expect(box[3]).toBeLessThanOrEqual(222);
    }
  });

  it("slides a long name inwards at the chart's edge, still over its dot", () => {
    // The neighbour takes the room on the left, so only above or below is left.
    const [placed] = placeNames([at(574, 120, "Al Montgomery-Featherstonehaugh"), at(490, 121, "Al Neighbour")], 600, 236);

    expect(placed.text).toBe("Montgomery-Featherstonehaugh");
    expect(placed.box[2]).toBeLessThan(596);
    expect(placed.box[0]).toBeLessThan(574);
    expect(placed.box[2]).toBeGreaterThan(574);
  });

  it("takes a place that covers no other dot, if there is one", () => {
    const [placed] = placeNames([at(200, 100, "Sam Alpha")], 600, 236, [{ x: 200, y: 80 }]);

    expect(placed).toMatchObject({ anchor: "start", x: 212 });
  });

  it("covers an unlit dot only when every place covers one", () => {
    const around = Array.from({ length: 100 }, (_, index) => ({ x: 155 + (index % 10) * 10, y: 55 + Math.floor(index / 10) * 10 }));

    const [placed] = placeNames([at(200, 100, "Sam Alpha")], 600, 236, around);

    expect(placed).toMatchObject({ anchor: "middle", y: 87 });
  });
});
