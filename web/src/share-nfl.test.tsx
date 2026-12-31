import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import main from "../fixtures/synthetic-nfl-main.json";
import showdown from "../fixtures/synthetic-nfl-showdown.json";
import { SolvingWorker } from "./nba-test-helpers";
import { NflView } from "./NflView";
import type { ShareCard } from "./share-card";
import { chooseSlate } from "./slate-menu-test-helpers";

const cards = vi.hoisted((): ShareCard[] => []);
vi.mock("./card-image", () => ({ cardImage: async (_: string, card: ShareCard) => { cards.push(card); return new File(["x"], "nfl.png", { type: "image/png" }); } }));

let files: Record<string, unknown>;
beforeEach(() => {
  localStorage.clear();
  cards.length = 0;
  SolvingWorker.all = [];
  files = { "/api/nfl/main": { ...main, time: "2026-12-30T23:41:00Z" }, "/api/nfl/showdown": { ...showdown, time: "2026-12-30T22:05:00Z" } };
  vi.stubGlobal("Worker", SolvingWorker as unknown as typeof Worker);
  vi.stubGlobal("fetch", vi.fn(async (url: string) => (files[url] ? Response.json(files[url]) : new Response("", { status: 404 }))));
  vi.stubGlobal("ClipboardItem", class {});
  vi.stubGlobal("navigator", { ...navigator, clipboard: { write: async () => {} } });
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const settle = () => act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); });
const click = (name: string) => act(async () => { fireEvent.click(screen.getByRole("button", { name })); });
/** Solves what is waiting, shares the lineup on screen and gives back its card. */
async function share() {
  await settle();
  for (const worker of SolvingWorker.all.filter((each) => !each.terminated)) worker.finish();
  await click("Share");
  return cards.at(-1)!;
}

it("shares a Main lineup with its matchups, large ownership and update time", async () => {
  render(<NflView />);
  const card = await share();

  expect([card.sport, card.rows.length, card.projections]).toEqual(["NFL", 9, "Projections updated Dec 30, 6:41 PM ET"]);
  const row = (slot: string) => card.rows.find((row) => row.slot === slot)!;
  expect(row("QB")).toMatchObject({ name: "Nutmeg Tryout", sub: ["FJD vs ELM"], ownership: "18.3%", projection: "25.8" });
  // FLEX doesn't say which position fills it, and this player has no ownership.
  expect(row("FLEX")).toMatchObject({ name: "Sorrel Placeholder", sub: ["RB", "BRZ vs APX"], ownership: undefined });
  expect(row("DST")).toMatchObject({ name: "BRZ Breezes", short: "BRZ Breezes" });
  expect(card.owned).toBeUndefined();
});

it("shares a Showdown lineup with the captain's own numbers, and when it was fetched", async () => {
  render(<NflView />);
  await settle();
  await chooseSlate("showdown:BRZ@APX");
  const card = await share();

  expect([card.rows.length, card.projections]).toEqual([6, "Projections fetched Dec 30, 5:05 PM ET"]);
  const [captain] = card.rows;
  const source = showdown.players.find((player) => player.player === captain.name)!;
  expect(captain).toMatchObject({ slot: "CPT", projection: source.cpt_projection!.toFixed(1) });
  expect(captain.sub).toEqual([source.position, source.team]);
});

it("puts no time on the made-up example", async () => {
  files = {};
  vi.stubEnv("DEV", true);
  render(<NflView />);
  expect((await share()).projections).toBeUndefined();
  vi.unstubAllEnvs();
});
