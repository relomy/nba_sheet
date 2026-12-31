import mono from "@fontsource-variable/jetbrains-mono/files/jetbrains-mono-latin-wght-normal.woff2?url";
import monoExt from "@fontsource-variable/jetbrains-mono/files/jetbrains-mono-latin-ext-wght-normal.woff2?url";
import type { CardLook } from "./card-pen";
import type { ShareCard } from "./share-card";

const INK = "#17181c";
const PAPER = "#fff";
const VOID = "#b80d28";
const LEFT = 38;
const RIGHT = 502;
const ITEM = LEFT + 58;
const PLAIN = { size: 18, weight: 600, spacing: -.03, color: INK };
const NAME = { size: 19.5, line: 23, weight: 800, spacing: -.03, color: INK };

/** The lineup as a till receipt from the salary cap's own store. */
export const receiptLook: CardLook<ShareCard> = {
  background: "#c8102e",
  fonts: [{ family: "Card Mono", url: mono }, { family: "Card Mono Ext", url: monoExt, ext: true }],
  draw(pen, card, height) {
    // The paper, torn at both ends.
    const teeth = (base: number, tip: number) => Array.from({ length: 57 }, (_, at): [number, number] => [18 + at * 9, at % 2 ? tip : base]);
    pen.polygon([...teeth(28, 16), ...teeth(height - 28, height - 16).reverse()], PAPER);

    pen.text(`THE ${card.cap} STORE`, LEFT, 44, { size: 33, line: 36, weight: 800, spacing: -.03, color: INK });
    const corner = { size: 18, line: 20, weight: 600, spacing: -.02, color: INK, align: "right" } as const;
    pen.text(`${card.sport} DFS`, RIGHT, 42, corner);
    pen.text(`${card.rows.length} ITEMS`, RIGHT, 62, corner);
    let y = 82;
    const cut = () => { pen.dashes(LEFT, RIGHT, y + 9, { line: 2, dash: [6, 458 / 46 - 6], color: INK }); y += 18; };
    cut();

    card.rows.forEach((row, index) => {
      const best = index === card.best;
      if (best) { pen.fill(LEFT - 6, y, RIGHT - LEFT + 12, 76, "#ffe600"); y += 3; }
      y += 2;
      pen.text(row.slot, LEFT, y, NAME);
      const salary = pen.text(row.salary, RIGHT, y, { ...NAME, align: "right" });
      const name = pen.fit([row.name.toUpperCase(), row.short.toUpperCase()], RIGHT - salary - 12 - ITEM - (row.locked ? 24 : 0), NAME);
      const wide = pen.text(name.text, ITEM, y, name.style);
      if (row.locked) pen.lock(ITEM + wide + 7, y + 3, 17, INK, true);
      pen.text(`${row.team}${row.ownership ? `  ${row.ownership} OWN` : ""}`, ITEM, y + 23, { ...PLAIN, line: 21 });
      pen.text(`${row.projection} PTS`, RIGHT, y + 23, { ...PLAIN, line: 21, align: "right" });
      if (best) { pen.text(`BEST VALUE: ${row.value} PER $1K`, ITEM, y + 44, { ...PLAIN, line: 22, weight: 800 }); y += 28; }
      y += 46;
    });
    cut();

    const fact = (label: string, value: string, color = INK) => {
      pen.text(label, LEFT, y, { ...PLAIN, line: 25, color });
      pen.text(value, RIGHT, y, { ...PLAIN, line: 25, color, align: "right" });
      y += 25;
    };
    const list = (label: string, names: string[], style: typeof PLAIN, icon = 0) => {
      if (!names.length) return;
      if (icon) pen.lock(LEFT, y + 4, 17, INK, true);
      const start = LEFT + icon + pen.text(label, LEFT + icon, y, { ...style, line: 25 }) + 12;
      for (const line of pen.wrap(names.map((name) => name.toUpperCase()), RIGHT - start, style)) {
        pen.text(line, RIGHT, y, { ...style, line: 25, align: "right" });
        y += 25;
      }
    };
    list("LOCKED", card.locked, PLAIN, 24);
    list("VOIDED", card.ignored, { ...PLAIN, weight: 800, color: VOID });
    if (card.locked.length || card.ignored.length) cut();
    fact(`${card.salary} USED`, card.owned ? `${card.owned} TOTAL OWNED` : "");
    if (card.builtIn) fact(`VS BUILT-IN ${card.builtIn.total}`, card.builtIn.difference.toUpperCase());

    const total = { size: 25, line: 27, weight: 800, color: INK };
    pen.text("TOTAL", LEFT, y + 35, total);
    pen.text("PROJ PTS", LEFT, y + 62, total);
    pen.text(card.total, RIGHT, y + 14, { size: 92, line: 92, weight: 800, spacing: -.07, tall: 1.2, color: INK, align: "right" });
    return y + 94 + 12 + 28;
  },
};
