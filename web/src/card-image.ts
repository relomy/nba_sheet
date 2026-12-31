import { cardPen, type CardContext, type CardLook } from "./card-pen";
import { panelLook } from "./panel-look";
import { receiptLook } from "./receipt-look";
import type { ShareCard } from "./share-card";

export type LookName = "lineup" | "receipt";
const LOOKS: Record<LookName, CardLook<ShareCard>> = { lineup: panelLook, receipt: receiptLook };

/** The images are 540 units wide and drawn at twice that. */
export const CARD_WIDTH = 540;
const SCALE = 2;

const loading = new Map<string, Promise<unknown>>();

/** A font slower than this is drawn without. */
const FONT_MS = 5000;

/** Loads a design's fonts once. One that can't load, or not in time, leaves its text in the next, which beats having no image. */
function loadFonts(look: CardLook<ShareCard>, card: ShareCard): Promise<unknown> {
  const beyondLatin = /[\u0100-\u02ff\u1e00-\u1eff]/.test(JSON.stringify(card));
  const fonts = Promise.all(look.fonts.filter(({ ext }) => !ext || beyondLatin).map(({ family, url, features }) => {
    const known = loading.get(family);
    if (known) return known;
    const face = new FontFace(family, `url(${url})`, { weight: "100 900", featureSettings: features ?? "normal" });
    const loaded = face.load().then((font) => document.fonts.add(font), () => { loading.delete(family); });
    loading.set(family, loaded);
    return loaded;
  }));
  return Promise.race([fonts, new Promise((resolve) => setTimeout(resolve, FONT_MS))]);
}

/** Draws a card and returns its height in units. `size` is told that height before anything visible is drawn. */
export function drawCard(context: CardContext, name: LookName, card: ShareCard, size: (height: number) => void): number {
  const look = LOOKS[name];
  const pen = cardPen(context, [...look.fonts.map(({ family }) => `"${family}"`), "system-ui", "sans-serif"].join(","));
  const height = look.draw(pen, card, 0);
  size(height);
  pen.fill(0, 0, CARD_WIDTH, height, look.background);
  look.draw(pen, card, height);
  return height;
}

/** A PNG of the lineup, as the plain panel or as the receipt. Rejects when the browser can't make one. */
export async function cardImage(name: LookName, card: ShareCard): Promise<File> {
  await loadFonts(LOOKS[name], card);
  const canvas = document.createElement("canvas");
  try {
    const context = canvas.getContext("2d");
    if (!context) throw new Error("This browser can't draw images.");
    drawCard(context, name, card, (height) => {
      canvas.width = CARD_WIDTH * SCALE;
      canvas.height = Math.round(height * SCALE);
      context.scale(SCALE, SCALE);
    });
    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/png"));
    if (!blob) throw new Error("This browser couldn't save the image.");
    return new File([blob], `${card.sport.toLowerCase()}-${name}.png`, { type: "image/png" });
  } finally {
    // Safari caps the memory of all canvases together, and is slow to let go of an unused one's.
    canvas.width = canvas.height = 0;
  }
}
