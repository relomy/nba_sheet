/** Where the large chart writes the lineup's surnames, so that no two overlap and none hides a lineup dot. */

type Anchor = "start" | "middle" | "end";
type Box = [left: number, top: number, right: number, bottom: number];

export type NameAt = { x: number; y: number; name: string };
export type PlacedName = { text: string; x: number; y: number; anchor: Anchor; box: Box };

/** Above, right, left, below, higher above, then the four corners: the first that fits. */
const PLACES: [dx: number, dy: number, anchor: Anchor][] = [[0, -13, "middle"], [12, 4, "start"], [-12, 4, "end"], [0, 21, "middle"], [0, -27, "middle"],
  [8, -9, "start"], [-8, -9, "end"], [8, 17, "start"], [-8, 17, "end"]];

const surname = (name: string) => name.replace(/ (Jr\.?|Sr\.?|II|III|IV|V)$/, "").split(" ").pop()!;

/** Roughly how wide a name is at the chart's 11.5px, erring wide. */
const widthOf = (text: string) => 4 + Math.max(text.length * 6.6, [...text].reduce((sum, letter) => sum + (/[MWmw]/.test(letter) ? 10.5 : /[A-Z]/.test(letter) ? 8 : /[iljrtfI.'-]/.test(letter) ? 4.5 : 6.8), 0));

const overlaps = (a: Box, b: Box) => a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3];
/** How close another lineup dot's centre may come to a name. */
const CLEAR = 7;
/** The chart's own words: "Better than the price" top right, and the salary scale along the bottom. */
const within = (dot: { x: number; y: number }, box: Box, by: number) => dot.x > box[0] - by && dot.x < box[2] + by && dot.y > box[1] - by && dot.y < box[3] + by;
const words = (width: number, height: number): Box[] => [[width - 137, 13, width - 12, 28], [0, height - 14, width, height]];

/** How far an unlit dot reaches from its centre. */
const UNLIT = 4;

/** `others` are the unlit dots, covered only when every place covers one. A player with no free place goes unnamed. */
export function placeNames(dots: NameAt[], width: number, height: number, others: { x: number; y: number }[] = []): PlacedName[] {
  const taken = words(width, height);
  const placed: PlacedName[] = [];
  for (const dot of dots) {
    const text = surname(dot.name);
    const wide = widthOf(text);
    const free = PLACES.flatMap(([dx, dy, anchor]): PlacedName[] => {
      // A centred name by an edge slides inwards, staying over or under its dot.
      const x = anchor === "middle" ? Math.min(Math.max(dot.x, wide / 2 + 5), width - 5 - wide / 2) : dot.x + dx;
      const left = anchor === "middle" ? x - wide / 2 : anchor === "end" ? x - wide : x;
      // The browser's line box for that size: 12px over the baseline, 3px under it.
      const box: Box = [left, dot.y + dy - 12, left + wide, dot.y + dy + 3];
      const clear = box[0] > 4 && box[2] < width - 4 && box[1] >= 0 && !taken.some((other) => overlaps(box, other))
        && !dots.some((other) => other !== dot && within(other, box, CLEAR));
      return clear ? [{ text, x, y: dot.y + dy, anchor, box }] : [];
    });
    const best = free.find(({ box }) => !others.some((other) => within(other, box, UNLIT))) ?? free[0];
    if (!best) continue;
    taken.push(best.box);
    placed.push(best);
  }
  return placed;
}
