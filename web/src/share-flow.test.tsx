import { act, cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import example from "../fixtures/synthetic-example-snapshot.json";
import { click, resetPage, SolvingWorker, startApp } from "./nba-test-helpers";
import type { ShareCard } from "./share-card";

/** The cards drawn, in order: jsdom has no canvas. */
const cards: { look: string; card: ShareCard }[] = [];
let downloads: string[] = [];
/** How drawing one ends; a test can hold it back or make it fail. */
let finish: (file: File) => Promise<File>;

beforeEach(() => {
  resetPage();
  cards.length = 0;
  downloads = [];
  finish = async (file) => file;
  vi.doMock("./card-image", () => ({ cardImage: async (look: string, card: ShareCard) => { cards.push({ look, card }); return finish(new File([card.total], `${look}.png`, { type: "image/png" })); } }));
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
    await settle();
    await click("Share");

    expect(downloads).toEqual([]);
    expect(screen.queryByText(/download|didn't/)).toBeNull();
    expect(screen.getByRole("button", { name: "Share" })).toBeDefined();
  });

  it("downloads the image when the phone refuses to share", async () => {
    onTouch(async () => { throw new DOMException("no", "NotAllowedError"); });
    await startApp();
    await settle();
    await click("Share");

    expect(downloads).toEqual(["lineup.png"]);
    expect(screen.getByText("Sharing didn't work, so it was downloaded instead.")).toBeDefined();
  });

  it("can be tapped again when even the download fails", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    const share = vi.fn(async () => {}).mockRejectedValueOnce(new DOMException("no", "NotAllowedError"));
    onTouch(share);
    vi.mocked(URL.createObjectURL).mockImplementationOnce(() => { throw new Error("no space"); });
    await startApp();
    await settle();
    await click("Share");
    expect(screen.getByText(/The image couldn't be made/)).toBeDefined();

    await click("Share");

    expect(share).toHaveBeenCalledTimes(2);
    expect(screen.getByRole("button", { name: "Shared" })).toBeDefined();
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

describe("tip-off times on the shared image", () => {
  /** The lineup's card, with some players' tip-offs changed: absent for none. */
  async function shared(tips: Record<string, string | undefined> = {}) {
    const snapshot = structuredClone(example) as typeof example & { players: { name: string; tipoff?: string }[] };
    for (const player of snapshot.players) if (player.name in tips) player.tipoff = tips[player.name];
    onDesktop(async () => {});
    await startApp(snapshot);
    await click("Share");
    return cards[0].card;
  }
  const lineOf = (card: ShareCard, name: string) => card.rows.find((row) => row.name === name)!.sub.join(" ");

  it("puts each player's ET tip-off after the team, in roster order, and says ET once", async () => {
    const card = await shared();
    expect(lineOf(card, "Austin Reaves")).toBe("SG/PG LAL 8:00p");
    expect(card.rows.map(({ slot }) => slot)).toEqual(["PG", "SG", "SF", "PF", "C", "G", "F", "UTIL"]);
    expect(card.easternTimes).toBe(true);
    expect(card.rows.flatMap(({ sub }) => sub).join(" ")).not.toContain("ET");
  });

  it("shows nothing for an unknown time", async () => {
    const card = await shared({ "Austin Reaves": undefined });
    expect(lineOf(card, "Austin Reaves")).toBe("SG/PG LAL");
  });

  it("names the day when anyone in the pool plays on another one", async () => {
    // Jalen Brunson isn't in the lineup.
    const card = await shared({ "Jalen Brunson": "2000-01-02T00:30:00Z" });
    expect(card.rows.map(({ name }) => name)).not.toContain("Jalen Brunson");
    expect(lineOf(card, "Austin Reaves")).toBe("SG/PG LAL Fri 8:00p");
  });

  it("says nothing of ET when no time is known", async () => {
    const card = await shared(Object.fromEntries(example.players.map(({ name }) => [name, undefined])));
    expect(card.easternTimes).toBe(false);
  });
});

describe("a phone's image that isn't ready", () => {
  const PREPARING = "Share, preparing the image";
  /** Holds every image back until its turn: `held[0]()` lets the first one finish. */
  function hold() {
    const held: (() => Promise<void>)[] = [];
    finish = (file) => new Promise((resolve) => { held.push(() => act(async () => resolve(file))); });
    return held;
  }

  it("says to wait, then opens the sheet in the tap itself", async () => {
    const share = vi.fn(async (_: { files: File[] }) => {});
    onTouch(share);
    const held = hold();
    await startApp();
    await settle();
    const button = screen.getByRole("button", { name: PREPARING });
    expect(button.getAttribute("aria-disabled")).toBe("true");
    await click(PREPARING);
    expect(within(button).getByText("Wait…").style.visibility).toBe("");
    expect([share.mock.calls.length, downloads]).toEqual([0, []]);

    await held[0]();
    expect(share).not.toHaveBeenCalled();
    const ready = screen.getByRole("button", { name: "Share" });
    expect(ready.getAttribute("aria-disabled")).toBeNull();
    // Nothing is awaited: a sheet asked for any later than the tap is refused.
    act(() => {
      ready.click();
      expect(share).toHaveBeenCalledTimes(1);
    });
    await settle();
    expect(downloads).toEqual([]);
  });

  it("never shares an older lineup's image that finishes last", async () => {
    const share = vi.fn(async (_: { files: File[] }) => {});
    onTouch(share);
    const held = hold();
    await startApp();
    await settle();
    await click("Edit Austin Reaves");
    await click("Exclude");
    await click("Optimize");
    SolvingWorker.last!.finish();
    await settle();
    expect(held).toHaveLength(2);

    await held[1]();
    await held[0]();
    await click("Share");

    const mine = cards[1].card.total;
    expect(mine).not.toBe(cards[0].card.total);
    expect(await share.mock.calls[0][0].files[0].text()).toBe(mine);
  });

  it("isn't left stuck when an image can't be made", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    const share = vi.fn(async () => {});
    onTouch(share);
    finish = async () => { throw new Error("no canvas"); };
    await startApp();
    await settle();

    finish = async (file) => file;
    await click("Share");
    expect(screen.getByText(/The image couldn't be made/)).toBeDefined();
    await settle();
    await click("Share");

    expect(share).toHaveBeenCalledTimes(1);
  });
});

describe("the receipt", () => {
  const tap = (times: number, { gap = 100, hold = 50, moved = 0, pressed = true } = {}) => act(async () => {
    const salary = screen.getByText("$50,000");
    for (let count = 0; count < times; count++) {
      const send = (type: string, clientX: number, after: number) => {
        const event = new MouseEvent(type, { bubbles: true, button: 0, clientX });
        Object.defineProperties(event, { isPrimary: { value: true }, timeStamp: { value: (clock += after) } });
        fireEvent(salary, event);
      };
      if (pressed) send("pointerdown", 0, gap - hold);
      send("pointerup", moved, hold);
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

  it.each([
    ["slow taps", { gap: 900 }], ["long presses", { gap: 480, hold: 450 }], ["drags", { moved: 30 }], ["releases of a press made elsewhere", { pressed: false }],
  ])("ignores %s", async (_, how) => {
    await startApp();
    await tap(8, how);
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
