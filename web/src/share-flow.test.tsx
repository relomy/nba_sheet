import { act, cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { click, resetPage, SolvingWorker, startApp } from "./nba-test-helpers";
import type { ShareCard } from "./share-card";

/** The cards drawn, in order: jsdom has no canvas. */
const cards: { look: string; card: ShareCard }[] = [];
let downloads: string[] = [];

beforeEach(() => {
  resetPage();
  cards.length = 0;
  downloads = [];
  vi.doMock("./card-image", () => ({ cardImage: async (look: string, card: ShareCard) => { cards.push({ look, card }); return new File(["x"], `${look}.png`, { type: "image/png" }); } }));
  URL.createObjectURL = vi.fn(() => "blob:x");
  URL.revokeObjectURL = vi.fn();
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { downloads.push(this.download); });
  // jsdom doesn't open or close dialogs.
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; this.dispatchEvent(new Event("close")); };
});
afterEach(() => { cleanup(); vi.doUnmock("./card-image"); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const settle = () => act(async () => { await new Promise((resolve) => setTimeout(resolve, 300)); });

/** A phone whose share sheet does what `share` does. */
function onTouch(share: (data: { files: File[] }) => Promise<void>) {
  vi.stubGlobal("matchMedia", (query: string) => ({ matches: query === "(pointer: coarse)", addEventListener: () => {}, removeEventListener: () => {} }));
  vi.stubGlobal("navigator", { ...navigator, canShare: () => true, share });
}
function onDesktop(write: (items: unknown[]) => Promise<void>) {
  vi.stubGlobal("ClipboardItem", class { constructor(readonly data: Record<string, Promise<File>>) {} });
  vi.stubGlobal("navigator", { ...navigator, clipboard: { write } });
}

describe("sharing the lineup as an image", () => {
  it("hands a phone's share sheet an image that was ready before the tap", async () => {
    const share = vi.fn(async (_: { files: File[] }) => {});
    onTouch(share);
    await startApp();
    await settle();
    expect(cards).toHaveLength(1);

    await click("Share");

    expect(share.mock.calls[0][0].files.map(({ name, type }) => [name, type])).toEqual([["lineup.png", "image/png"]]);
    expect(cards).toHaveLength(1);
    expect(screen.getByRole("button", { name: "Shared" })).toBeDefined();
  });

  it("says nothing when the share sheet is closed", async () => {
    onTouch(async () => { throw new DOMException("closed", "AbortError"); });
    await startApp();
    await click("Share");

    expect(downloads).toEqual([]);
    expect(screen.queryByText(/download|didn't/)).toBeNull();
    expect(screen.getByRole("button", { name: "Share" })).toBeDefined();
  });

  it("downloads the image when the phone refuses to share", async () => {
    onTouch(async () => { throw new DOMException("no", "NotAllowedError"); });
    await startApp();
    await click("Share");

    expect(downloads).toEqual(["lineup.png"]);
    expect(screen.getByText("Sharing didn't work, so it was downloaded instead.")).toBeDefined();
  });

  it("copies the image on a desktop, and draws nothing until asked", async () => {
    const write = vi.fn(async (_: unknown[]) => {});
    onDesktop(write);
    await startApp();
    await settle();
    expect(cards).toHaveLength(0);

    await click("Share");

    const [item] = write.mock.calls[0][0] as { data: Record<string, Promise<File>> }[];
    expect((await item.data["image/png"]).name).toBe("lineup.png");
    expect(screen.getByRole("button", { name: "Copied" })).toBeDefined();
    expect(downloads).toEqual([]);
  });

  it("downloads the image when the clipboard is refused or missing", async () => {
    onDesktop(async () => { throw new DOMException("no", "NotAllowedError"); });
    await startApp();
    await click("Share");
    vi.stubGlobal("navigator", { ...navigator, clipboard: undefined });
    await click("Share");

    expect(downloads).toEqual(["lineup.png", "lineup.png"]);
    expect(screen.getByText("The image couldn't be copied, so it was downloaded instead.")).toBeDefined();
  });

  it("shares the lineup on screen", async () => {
    onDesktop(async () => {});
    await startApp();
    await click("Share");
    await click("Edit Austin Reaves");
    await click("Exclude");
    await click("Optimize");
    SolvingWorker.last!.finish();
    await click("Share");

    const [builtIn, mine] = cards.map(({ card }) => card);
    expect([builtIn.total, builtIn.builtIn, builtIn.ignored]).toEqual(["254.3", undefined, []]);
    expect(mine.builtIn!.total).toBe("254.3");
    expect(mine.ignored).toEqual(["Reaves"]);
    expect(mine.rows.map(({ name }) => name)).not.toContain("Austin Reaves");
  });
});

describe("the receipt", () => {
  const tap = (times: number, gap = 100) => act(async () => {
    const salary = screen.getByText("$50,000");
    for (let count = 0; count < times; count++) {
      const event = new MouseEvent("pointerup", { bubbles: true, button: 0 });
      Object.defineProperties(event, { isPrimary: { value: true }, timeStamp: { value: (clock += gap) } });
      fireEvent(salary, event);
    }
  });
  let clock = 0;

  it("opens on five quick taps of the salary, shares its own image and closes", async () => {
    onDesktop(async () => {});
    await startApp();
    await tap(4);
    expect(screen.queryByRole("dialog")).toBeNull();
    await tap(1);
    await settle();

    const receipt = within(screen.getByRole("dialog", { name: "Receipt" }));
    expect(receipt.getByRole("img").getAttribute("alt")).toContain("Austin Reaves");
    await act(async () => { fireEvent.click(receipt.getByRole("button", { name: "Share" })); });
    expect(cards.map(({ look }) => look)).toEqual(["receipt"]);
    expect(receipt.getByRole("status").textContent).toBe("Copied the image.");

    await click("Close");
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("ignores slow taps", async () => {
    await startApp();
    await tap(8, 900);
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
