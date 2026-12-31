import geist from "@fontsource-variable/geist/files/geist-latin-wght-normal.woff2?url";
import geistExt from "@fontsource-variable/geist/files/geist-latin-ext-wght-normal.woff2?url";
import type { CardLook } from "./card-pen";
import type { ShareCard } from "./share-card";

/** How bright the light behind the total is, and how strong the bars behind the rows are; 0 turns either off. */
const GLOW = .36;
const BARS = .13;

/* The dark theme's tokens from base.css. A canvas can't read them, and the image is dark whichever theme is on. */
const TEXT = "oklch(.97 .008 260)";
const MUTED = "oklch(.77 .03 260)";
const BORDER = "oklch(.29 .03 264)";
/* Lighter than MUTED, to read well over the glow and over the bars. */
const ON_GLOW = "oklch(.88 .025 260)";
const ON_BAR = "oklch(.86 .025 260)";

type Hue = [lightness: number, chroma: number, hue: number];
const GUARD: Hue = [.8, .1, 220];
const FORWARD: Hue = [.82, .13, 80];
const CENTRE: Hue = [.76, .14, 350];
const POSITIONS: Record<string, Hue> = {
  PG: GUARD, SG: GUARD, SF: FORWARD, PF: FORWARD, C: CENTRE,
  QB: [.76, .12, 250], RB: [.78, .14, 60], WR: [.76, .14, 350], TE: [.83, .15, 130], DST: [.76, .11, 300], K: [.8, .03, 260],
};
const OTHER: Hue = [.77, .03, 260];
const oklch = ([lightness, chroma, hue]: Hue, alpha = 1) => `oklch(${lightness} ${chroma} ${hue} / ${alpha})`;
/** The colour mixed with a little white, for a slot's letters on their own bar. */
const pale = ([lightness, chroma, hue]: Hue): Hue => [lightness * .72 + .28, chroma * .72, hue];
const light = (share: number) => `rgba(117,167,255,${GLOW * share})`;

const LEFT = 18;
const RIGHT = 522;
const NAME = 78;
const ROW = 64;
const [SMALL, BODY] = [{ size: 17, line: 20, color: ON_GLOW }, { size: 18, line: 25, color: ON_GLOW }];
const NUMBER = { size: 19.5, line: 24, color: TEXT, align: "right" } as const;
const NAME_STYLE = { size: 20.5, line: 26, weight: 580, spacing: -.012, color: TEXT };
const LIST = { size: 18, line: 27, color: MUTED };

/** The lineup panel itself, tidied, with a light behind its total and a bar per projection: the image the Share button makes. */
export const panelLook: CardLook<ShareCard> = {
  background: "oklch(.165 .022 264)",
  fonts: [
    // Its own copy of the page's font, because a canvas has no other way to ask for tabular figures.
    { family: "Card Geist", url: geist, features: '"tnum"' },
    { family: "Card Geist Ext", url: geistExt, ext: true },
  ],
  draw(pen, card) {
    const owned = card.rows.some(({ ownership }) => ownership !== undefined);
    // Without ownership the salary moves into its column, and the names get the room.
    const [own, salary] = owned ? [452, 378] : [0, 452];

    if (GLOW) pen.glow(92, 44, 330, 135, [[0, light(1)], [.35, light(.56)], [.7, light(.17)], [1, light(0)]]);
    const total = pen.text(card.total, LEFT, 22, { size: 58, line: 46, weight: 640, spacing: -.04, color: GLOW ? [[.3, "#fff"], [.95, "#cfe1ff"]] : TEXT });
    pen.text("projected", LEFT + total + 12, 48.5, { size: 19, line: 20, color: ON_GLOW });
    if (card.builtIn) pen.text(`${card.builtIn.difference} ${card.builtIn.difference === "level" ? "with" : "vs"} built-in`, RIGHT, 46.25, { ...BODY, align: "right" });
    pen.text(`${card.salary} used`, LEFT, 94, BODY);
    if (card.owned) pen.text(`${card.owned} total owned`, RIGHT, 94, { ...BODY, align: "right" });

    pen.text("Slot", LEFT, 146, SMALL);
    const heading = pen.text("Player", NAME, 146, SMALL);
    if (card.easternTimes) pen.text("· times ET", NAME + heading + 6, 146, { ...SMALL, color: MUTED });
    pen.text("Salary", salary, 136, { ...SMALL, align: "right" });
    pen.text("/$1K", salary, 156, { ...SMALL, align: "right" });
    if (owned) pen.text("Own", own, 146, { ...SMALL, align: "right" });
    pen.text("Proj", RIGHT, 146, { ...SMALL, align: "right" });

    let y = 179;
    for (const row of card.rows) {
      const hue = POSITIONS[row.position] ?? OTHER;
      if (BARS && row.share > 0) pen.fill(0, y, 540 * row.share, ROW, [[0, oklch(hue, BARS)], [.75, oklch(hue, BARS)], [1, oklch(hue, 0)]]);
      pen.outline(LEFT, y + 16.5, 52, 31, { radius: 9, line: 1.5, color: oklch(hue), alpha: .7 });
      pen.text(row.slot, LEFT + 26, y + 16.5, { size: 17, line: 31, weight: 660, align: "center", color: oklch(pale(hue)) });
      if (row.locked) pen.lock(NAME, y + 12.5, 17, TEXT);
      const name = NAME + (row.locked ? 23 : 0);
      const fitted = pen.fit([row.name, row.short], salary - 70 - name, NAME_STYLE);
      pen.text(fitted.text, name, y + 8, fitted.style);
      let x = NAME;
      for (const piece of row.sub) x += pen.text(piece, x, y + 34, { size: 17.5, line: 22, color: ON_BAR }) + 7.5;
      pen.text(row.salary, salary, y + 9, NUMBER);
      pen.text(row.value, salary, y + 33, { size: 17.5, line: 22, color: ON_BAR, align: "right" });
      if (owned) pen.text(row.ownership ?? "–", own, y + 20, NUMBER);
      pen.text(row.projection, RIGHT, y + 20, { size: 28, line: 24, weight: 620, spacing: -.035, color: TEXT, align: "right" });
      y += ROW;
      pen.fill(NAME, y - 1.5, RIGHT - NAME, 1.5, BORDER);
    }

    const lists = [["Locked", card.locked], ["Ignored", card.ignored]] as const;
    if (lists.some(([, names]) => names.length)) y += 16;
    for (const [label, names] of lists) {
      if (names.length) pen.text(label, LEFT, y, { ...LIST, weight: 580, color: TEXT });
      for (const line of pen.wrap(names, RIGHT - LEFT - 80, LIST)) { pen.text(line, LEFT + 80, y, LIST); y += LIST.line; }
    }
    if (card.projections) {
      y += lists.some(([, names]) => names.length) ? 6 : 16;
      pen.text(card.projections, LEFT, y, { size: 16, line: 24, color: MUTED });
      y += 24;
    }
    return y + 20;
  },
};
