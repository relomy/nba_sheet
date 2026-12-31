/** Only the canvas calls the shared images need, so a test can pass a recording fake. */
export type CardContext = Pick<CanvasRenderingContext2D,
  | "beginPath" | "closePath" | "createLinearGradient" | "createRadialGradient" | "fill" | "fillRect" | "fillStyle" | "fillText" | "font" | "globalAlpha" | "letterSpacing" | "lineJoin"
  | "lineTo" | "lineWidth" | "measureText" | "moveTo" | "restore" | "roundRect" | "save" | "scale" | "setLineDash" | "stroke" | "strokeStyle"
  | "arc" | "textAlign" | "textBaseline" | "translate">;

/** Colours along a gradient, each at its place from 0 to 1. To fade out, end on the same colour with no opacity. */
export type Fade = [at: number, color: string][];

export type TextStyle = {
  size: number;
  /** A fade runs down the letters, from the top of the font's box to its foot. */
  color: string | Fade;
  weight?: number;
  /** The line's height; the text sits in it as it would in CSS. */
  line?: number;
  align?: "left" | "right" | "center";
  /** Letter spacing in ems. */
  spacing?: number;
  /** Stretches the letters upwards from the baseline. */
  tall?: number;
};

/** The least a long name shrinks to, as a share of its size. */
const SMALLEST = .85;

/** CSS-like text, boxes and lines on a canvas, in one font family. */
export function cardPen(context: CardContext, family: string) {
  const within = (draw: () => void) => { context.save(); draw(); context.restore(); };
  const along = (gradient: CanvasGradient, fade: Fade) => { for (const [at, color] of fade) gradient.addColorStop(at, color); return gradient; };
  const paint = (color: string | Fade, ...line: Parameters<CardContext["createLinearGradient"]>) =>
    typeof color === "string" ? color : along(context.createLinearGradient(...line), color);
  const use = ({ size, weight = 400, spacing = 0 }: Omit<TextStyle, "color">) => {
    context.font = `${weight} ${size}px ${family}`;
    context.letterSpacing = `${spacing * size}px`;
  };
  const measure = (text: string, style: Omit<TextStyle, "color">) => {
    let size!: TextMetrics;
    within(() => { use(style); size = context.measureText(text); });
    return size;
  };
  const width = (text: string, style: Omit<TextStyle, "color">) => measure(text, style).width;

  return {
    width,
    /** The first of `texts` that fits, else the last one, a little smaller and then cut with an ellipsis. */
    fit(texts: string[], max: number, style: TextStyle): { text: string; style: TextStyle } {
      const whole = texts.find((text) => width(text, style) <= max);
      if (whole !== undefined) return { text: whole, style };
      const last = texts.at(-1)!;
      const smaller = { ...style, size: style.size * Math.max(SMALLEST, max / width(last, style) - .005) };
      if (width(last, smaller) <= max) return { text: last, style: smaller };
      let cut = [...last];
      while (cut.length && width(`${cut.join("")}…`, smaller) > max) cut = cut.slice(0, -1);
      return { text: `${cut.join("").trimEnd()}…`, style: smaller };
    },
    /** `names` with commas, over as many lines as they need. A name is never split between lines. */
    wrap(names: string[], max: number, style: Omit<TextStyle, "color">): string[] {
      const lines: string[] = [];
      names.forEach((name, index) => {
        const piece = index < names.length - 1 ? `${name},` : name;
        const joined = lines.length ? `${lines.at(-1)} ${piece}` : "";
        if (joined && width(joined, style) <= max) lines[lines.length - 1] = joined;
        else lines.push(piece);
      });
      return lines;
    },
    /** Draws one line of text whose line box starts at `top`. Returns its width. */
    text(text: string, x: number, top: number, style: TextStyle): number {
      const { width: wide, fontBoundingBoxAscent: ascent, fontBoundingBoxDescent: descent } = measure(text, style);
      const { line = style.size, align = "left", tall = 1 } = style;
      // On a whole pixel of an image drawn at twice its size, so the letters' feet stay sharp.
      const baseline = Math.floor((top + (line - ascent - descent) / 2 + ascent) * 2) / 2;
      within(() => {
        use(style);
        context.textAlign = "left";
        context.textBaseline = "alphabetic";
        context.fillStyle = paint(style.color, 0, -ascent, 0, descent);
        context.translate(align === "left" ? x : align === "right" ? x - wide : x - wide / 2, baseline);
        context.scale(1, tall);
        context.fillText(text, 0, 0);
      });
      return wide;
    },
    /** A box. A fade runs from its left to its right. */
    fill(x: number, y: number, w: number, h: number, color: string | Fade) {
      within(() => { context.fillStyle = paint(color, x, 0, x + w, 0); context.fillRect(x, y, w, h); });
    },
    /** An ellipse of light that fades from its centre to its edge. */
    glow(x: number, y: number, rx: number, ry: number, fade: Fade) {
      within(() => {
        context.translate(x, y);
        context.scale(rx, ry);
        context.fillStyle = along(context.createRadialGradient(0, 0, 0, 0, 0, 1), fade);
        context.fillRect(-1, -1, 2, 2);
      });
    },
    /** A rounded outline, `w` by `h` from edge to edge. */
    outline(x: number, y: number, w: number, h: number, { radius, line, color, alpha }: { radius: number; line: number; color: string; alpha: number }) {
      within(() => {
        context.globalAlpha = alpha;
        context.strokeStyle = color;
        context.lineWidth = line;
        context.beginPath();
        context.roundRect(x + line / 2, y + line / 2, w - line, h - line, radius - line / 2);
        context.stroke();
      });
    },
    dashes(x1: number, x2: number, y: number, { line, dash, color }: { line: number; dash: number[]; color: string }) {
      within(() => {
        context.strokeStyle = color;
        context.lineWidth = line;
        context.setLineDash(dash);
        context.beginPath();
        context.moveTo(x1, y);
        context.lineTo(x2, y);
        context.stroke();
      });
    },
    polygon(points: [x: number, y: number][], color: string) {
      within(() => {
        context.fillStyle = color;
        context.beginPath();
        points.forEach(([x, y], index) => (index ? context.lineTo(x, y) : context.moveTo(x, y)));
        context.closePath();
        context.fill();
      });
    },
    /** A padlock in a square of `size`, with an open or a filled body. */
    lock(x: number, y: number, size: number, color: string, solid = false) {
      within(() => {
        context.translate(x, y);
        context.scale(size / 16, size / 16);
        context.strokeStyle = color;
        context.fillStyle = color;
        context.lineWidth = solid ? 2 : 1.6;
        context.lineJoin = "round";
        context.beginPath();
        context.moveTo(4.8, 7);
        context.lineTo(4.8, 4.7);
        context.arc(8, 4.7, 3.2, Math.PI, 0);
        context.lineTo(11.2, 7);
        context.stroke();
        context.beginPath();
        context.roundRect(2.4, 7, 11.2, 7.6, 1.6);
        if (solid) context.fill();
        else context.stroke();
      });
    },
  };
}

export type CardPen = ReturnType<typeof cardPen>;

/** One design for a shared image. */
export type CardLook<Card> = {
  background: string;
  /** Font files by family name, in the order a letter is looked for. The `ext` ones load only for a name that needs them. */
  fonts: { family: string; url: string; ext?: boolean; features?: string }[];
  /** Draws the card and returns its height. It is drawn twice: first with a height of 0, to learn the real one. */
  draw: (pen: CardPen, card: Card, height: number) => number;
};
