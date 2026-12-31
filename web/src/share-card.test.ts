import { describe, expect, it } from "vitest";
import { drawCard, type LookName } from "./card-image";
import type { CardContext } from "./card-pen";
import { SLOTS, type LineupPick, type Player } from "./model";
import { shareCard, type ShareCard, type ShareSport } from "./share-card";

const player = (name: string, extra: Partial<Player> = {}): Player => ({
  id: name, name, team: "TOR", positions: ["PG"], salary: 5000, projection: 30, minutes: 30, ownership: 20, locked: false, excluded: false, ...extra,
});
const NAMES = ["Jamal Shead", "Lauri Markkanen", "Zion Williamson", "Alexandre Sarr", "Tyrese Maxey", "Jakob Poeltl", "Paul Reed", "Jalen Williams"];
const sport: ShareSport = { name: "NBA", row: ({ player: { team, ownership } }) => ({ sub: [team], ownership }) };
const lineup = (changes: Record<string, Partial<Player>> = {}): LineupPick[] => SLOTS.map((slot, at) => ({ slot, player: player(NAMES[at], changes[NAMES[at]]) }));

function card({ picks = lineup(), others = [], viewing = "mine", builtIn = lineup() }: { picks?: LineupPick[]; others?: Player[]; viewing?: "mine" | "builtin"; builtIn?: LineupPick[] } = {}) {
  return shareCard({ sport, viewing, picks, salaryCap: 50000, session: { players: [...others, ...picks.map(({ player }) => player)], builtIn } });
}

describe("what a shared image says", () => {
  it("totals the lineup and compares Mine with Built-in", () => {
    const { total, salary, owned, builtIn, cap } = card({ picks: lineup({ "Jamal Shead": { projection: 27.9 } }) });
    expect({ total, salary, owned, builtIn, cap }).toEqual({
      total: "237.9", salary: "$40,000", owned: "160%", cap: "$50K", builtIn: { total: "240.0", difference: "−2.1" },
    });
  });

  it("lists every locked player, the lineup's first, and only the players the user excluded", () => {
    const said = card({
      picks: lineup({ "Zion Williamson": { locked: true } }),
      others: [player("Josh Hart", { locked: true }), player("Bam Adebayo", { excluded: true }), player("Dropped Bythesolver")],
      builtIn: [{ slot: "PG", player: player("Dropped Bythesolver") }],
    });
    expect(said.locked).toEqual(["Williamson", "Hart"]);
    expect(said.ignored).toEqual(["Adebayo"]);
    expect(said.rows.filter(({ locked }) => locked).map(({ name }) => name)).toEqual(["Zion Williamson"]);
  });

  it("leaves the user's choices and the comparison off Built-in", () => {
    const said = card({ viewing: "builtin", picks: lineup({ "Zion Williamson": { locked: true } }), others: [player("Bam Adebayo", { excluded: true })] });
    expect([said.locked, said.ignored, said.builtIn, said.rows.some(({ locked }) => locked)]).toEqual([[], [], undefined, false]);
  });

  it("adds an initial, then the full name, where a surname is not enough", () => {
    const { ignored } = card({ others: [
      player("Naz Reed", { excluded: true }), player("Jaylin Williams", { excluded: true }), player("Nene", { excluded: true }), player("Kelly Oubre Jr.", { excluded: true }),
    ] });
    expect(ignored).toEqual(["N. Reed", "Jaylin Williams", "Nene", "Oubre Jr."]);
  });

  it("gives no total ownership when a player has none", () => {
    const said = card({ picks: lineup({ "Paul Reed": { ownership: undefined } }) });
    expect(said.owned).toBeUndefined();
    expect(said.rows.map(({ ownership }) => ownership)).toContain(undefined);
  });

  it("measures each projection against the lineup's highest, and copes with none", () => {
    const { rows } = card({ picks: lineup({ "Tyrese Maxey": { projection: 40 }, "Paul Reed": { projection: 0 }, "Jamal Shead": { projection: Number.NaN } }) });
    const of = (name: string) => { const row = rows.find((row) => row.name === name)!; return [row.projection, row.share]; };
    expect([of("Tyrese Maxey"), of("Zion Williamson"), of("Paul Reed"), of("Jamal Shead")]).toEqual([["40.0", 1], ["30.0", .75], ["0.0", 0], ["–", 0]]);
    const none = card({ picks: lineup(Object.fromEntries(NAMES.map((name) => [name, { projection: 0 }]))) });
    expect(none.rows.map(({ share }) => share)).toEqual(NAMES.map(() => 0));
  });

  it.each([Number.NaN, Infinity, -Infinity])("shows a dash, not a partial total or a comparison, for a projection of %s", (projection) => {
    const broken = lineup({ "Paul Reed": { projection } });
    const mine = card({ picks: broken });
    expect([mine.total, mine.builtIn]).toEqual(["–", undefined]);
    expect(mine.rows.map(({ projection, value, share }) => [projection, value, share])).toEqual(NAMES.map((name) => (name === "Paul Reed" ? ["–", "–", 0] : ["30.0", "6.00", 1])));
    const against = card({ builtIn: broken });
    expect([against.total, against.builtIn]).toEqual(["240.0", undefined]);
  });

  it("never shortens a defense's name", () => {
    const { ignored, rows } = card({
      picks: lineup({ "Jamal Shead": { name: "KC DST", positions: ["DST"] } }),
      others: [player("BUF DST", { positions: ["DST"], excluded: true }), player("Bam Adebayo", { excluded: true })],
    });
    expect(ignored).toEqual(["BUF DST", "Adebayo"]);
    expect(rows[0].short).toBe("KC DST");
  });

  it("finds the best value", () => {
    const said = card({ picks: lineup({ "Alexandre Sarr": { salary: 4000 } }) });
    expect(said.rows[said.best].name).toBe("Alexandre Sarr");
  });
});

it("dates the lineup image's projections below everything else, but not the receipt's", () => {
  const projections = "Projections updated Dec 30, 6:41 PM ET";
  for (const said of [card(), { ...card(), locked: ["Shead"] }]) {
    const dated = drawn("lineup", { ...said, projections });
    expect(dated.words.at(-1)).toBe(projections);
    expect(dated.height).toBeGreaterThan(drawn("lineup", said).height);
    expect(drawn("receipt", { ...said, projections }).words).toEqual(drawn("receipt", said).words);
  }
});

it("says once, on the lineup image only, that its times are ET", () => {
  const said = { ...card(), easternTimes: true };
  expect(drawn("lineup", said).words.filter((word) => word.includes("ET"))).toEqual(["· times ET"]);
  expect(drawn("lineup", card()).words.join(" ")).not.toContain("ET");
  expect(drawn("receipt", said).words).toEqual(drawn("receipt", card()).words);
});

it("fits the longest second line before the value on its right", () => {
  const said = card();
  const sub = ["PG/SG", "WAS", "Wed 12:30p"];
  const { texts } = drawn("lineup", { ...said, rows: said.rows.map((row) => ({ ...row, sub })) });
  const [last, value] = ["Wed 12:30p", "6.00"].map((word) => texts.find(({ text }) => text === word)!);
  expect(last.x + last.width).toBeLessThan(value.x);
});

/** Draws on a canvas whose letters are all half an em wide, and says where the text went. */
function drawn(look: LookName, said: ShareCard) {
  const texts: { text: string; x: number; width: number }[] = [];
  let origin = 0;
  const context = new Proxy({ font: "" } as Record<string, unknown>, {
    get: (target, key: string) => key in target ? target[key]
      : key === "measureText" ? (text: string) => ({ width: text.length * parseFloat(String(target.font).split(" ")[1]) / 2, fontBoundingBoxAscent: 10, fontBoundingBoxDescent: 3 })
      : key.endsWith("Gradient") ? () => ({ addColorStop: () => {} })
      : key === "translate" ? (x: number) => { origin = x; }
      : key === "fillText" ? (text: string) => { texts.push({ text, x: origin, width: text.length * parseFloat(String(target.font).split(" ")[1]) / 2 }); }
      : () => {},
    set: (target, key: string, value) => { target[key] = value; return true; },
  }) as unknown as CardContext;
  let height = 0;
  drawCard(context, look, said, (measured) => { height = measured; texts.length = 0; });
  return { height, texts, words: texts.map(({ text }) => text) };
}

describe.each<[LookName, string, string]>([["lineup", "Locked", "Ignored"], ["receipt", "LOCKED", "VOIDED"]])("the %s image", (look, locked, ignored) => {
  const many = ["Gilgeous-Alexander", "Antetokounmpo", "Caldwell-Pope", "Finney-Smith", "Wembanyama", "Valanciunas", "Bogdanovic"];

  it("has a line for the locked and the ignored only when there are some", () => {
    const some = drawn(look, { ...card(), locked: ["Shead"], ignored: ["P. Reed"] });
    const none = drawn(look, card());
    expect(some.words).toEqual(expect.arrayContaining([locked, ignored]));
    expect(none.words).not.toContain(locked);
    expect(none.words).not.toContain(ignored);
    expect(none.height).toBeLessThan(some.height);
  });

  it("grows until every name of a long list is on it", () => {
    const short = drawn(look, { ...card(), ignored: ["Reed"] });
    const long = drawn(look, { ...card(), ignored: many });
    for (const name of many) expect(long.words.join(" ").toLowerCase()).toContain(name.toLowerCase());
    expect(long.height).toBeGreaterThan(short.height);
  });

  it("keeps all of its text inside the image, whatever a player is called", () => {
    const said = card({ picks: lineup({ "Jamal Shead": { name: "Wolfeschlegel Steinhausen-Bergerdorff-Montgomery-Alexander", locked: true } }) });
    const { texts, words } = drawn(look, { ...said, ignored: many });
    expect(words.some((word) => word.endsWith("…"))).toBe(true);
    for (const { x, width } of texts) { expect(x).toBeGreaterThanOrEqual(0); expect(x + width).toBeLessThanOrEqual(540); }
  });
});
