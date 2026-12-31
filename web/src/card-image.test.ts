import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cardImage } from "./card-image";
import type { ShareCard } from "./share-card";

const card: ShareCard = { sport: "NBA", cap: "$50K", total: "0.0", salary: "$0", rows: [], easternTimes: false, best: -1, locked: [], ignored: [] };
let canvas: HTMLCanvasElement;
let blob: Blob | null;
/** The canvas's size as it is saved. */
let saved: number[];

beforeEach(() => {
  blob = new Blob(["x"]);
  vi.stubGlobal("FontFace", class { load() { return Promise.reject(new Error("offline")); } });
  const context = new Proxy({} as Record<string, unknown>, {
    get: (target, key: string) => key in target ? target[key] : key === "measureText" ? () => ({ width: 1, fontBoundingBoxAscent: 1, fontBoundingBoxDescent: 1 }) : () => ({ addColorStop: () => {} }),
  });
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(context as never);
  vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation(function (this: HTMLCanvasElement, done) {
    canvas = this; saved = [this.width, this.height];
    done(blob);
  });
});
afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

it("lets go of the canvas's memory, whether or not the image was saved", async () => {
  expect((await cardImage("lineup", card)).name).toBe("nba-lineup.png");
  expect(saved[0]).toBe(1080);
  expect([canvas.width, canvas.height]).toEqual([0, 0]);

  blob = null;
  await expect(cardImage("lineup", card)).rejects.toThrow();
  expect([canvas.width, canvas.height]).toEqual([0, 0]);
});

it("doesn't wait for ever for a font", async () => {
  vi.useFakeTimers();
  vi.stubGlobal("FontFace", class { load() { return new Promise(() => {}); } });
  const made = cardImage("receipt", card);
  await vi.advanceTimersByTimeAsync(5000);
  expect((await made).name).toBe("nba-receipt.png");
});
