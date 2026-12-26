import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import main from "../fixtures/synthetic-nfl-main.json";
import showdown from "../fixtures/synthetic-nfl-showdown.json";
import { SolvingWorker } from "./nba-test-helpers";
import { showdownKey } from "./nfl-lineup";
import { NflView } from "./NflView";

type Row = Record<string, unknown>;
const FIRST = "2026-12-26T21:30:00+00:00";
const SECOND = "2026-12-27T18:00:00+00:00";
const NOTE = "No upcoming Showdown games in the latest data";
let files: Record<string, unknown>;

const games = (kickoffs: Record<string, string | undefined>) => ({
  ...showdown,
  players: showdown.players.map(({ kickoff: _kickoff, ...row }: Row) => {
    const kickoff = kickoffs[row.slate as string];
    return kickoff ? { ...row, kickoff } : row;
  }),
});

beforeEach(() => {
  localStorage.clear();
  SolvingWorker.all = [];
  files = { "/api/nfl/main": main, "/api/nfl/showdown": games({ "BRZ@APX": FIRST, "DUN@CLD": SECOND }) };
  vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
  vi.stubGlobal("Worker", SolvingWorker as unknown as typeof Worker);
  vi.stubGlobal("fetch", vi.fn(async (url: string) => Response.json(files[url])));
  vi.spyOn(console, "error").mockImplementation(() => {});
});
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const settle = () => act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); });
const at = (time: string) => vi.setSystemTime(Date.parse(time));
const show = async () => { render(<NflView />); await settle(); };
const onPhone = () => vi.stubGlobal("matchMedia", (query: string) => ({ matches: query === "(max-width: 700px)", addEventListener: () => {}, removeEventListener: () => {} }));
const menu = () => screen.getByRole<HTMLSelectElement>("combobox", { name: "Slate" });
const labels = () => within(menu()).getAllByRole("option").map((option) => option.textContent);

describe("started Showdown games", () => {
  it("lists upcoming games first and marks the started one in place of its time", async () => {
    at("2026-12-26T22:00:00+00:00");
    files["/api/nfl/showdown"] = games({ "BRZ@APX": FIRST, "DUN@CLD": SECOND });
    await show();
    expect(labels()).toEqual(["Main slate", "CLD / DUN · Sun 1:00 PM ET", "APX / BRZ · Started"]);
    expect(screen.queryByText(NOTE)).toBeNull();
  });

  it("marks nothing before kickoff, and marks at the exact kickoff", async () => {
    at("2026-12-26T21:29:59+00:00");
    await show();
    expect(labels()).toEqual(["Main slate", "APX / BRZ · Sat 4:30 PM ET", "CLD / DUN · Sun 1:00 PM ET"]);
    cleanup();
    at(FIRST);
    await show();
    expect(labels()[2]).toBe("APX / BRZ · Started");
  });

  it("uses the short label on a phone, before and after kickoff", async () => {
    onPhone();
    at("2026-12-26T21:00:00+00:00");
    await show();
    expect(labels()).toEqual(["Main slate", "APX / BRZ · 4:30p", "CLD / DUN · 1:00p"]);
    cleanup();
    at("2026-12-26T22:00:00+00:00");
    await show();
    expect(labels()).toEqual(["Main slate", "CLD / DUN · 1:00p", "APX / BRZ · Started"]);
    expect(Math.max(...labels().map((label) => label!.length))).toBeLessThanOrEqual(20);
  });

  it("still names a started game's kickoff under Slate details", async () => {
    at("2026-12-26T22:00:00+00:00");
    await show();
    fireEvent.change(menu(), { target: { value: showdownKey("BRZ@APX") } });
    await settle();
    expect(screen.getByText("Showdown · APX / BRZ · Sat 4:30 PM ET")).toBeTruthy();
  });

  it("keeps a started game selectable, and says when none is upcoming", async () => {
    at("2026-12-28T00:00:00+00:00");
    await show();
    expect(screen.queryByText(NOTE)).toBeNull();
    fireEvent.change(menu(), { target: { value: showdownKey("BRZ@APX") } });
    await settle();
    expect(menu().value).toBe(showdownKey("BRZ@APX"));
    expect(screen.getByText(NOTE)).toBeTruthy();
    expect(labels().slice(1)).toEqual(["APX / BRZ · Started", "CLD / DUN · Started"]);
    fireEvent.change(menu(), { target: { value: "main" } });
    await settle();
    expect(screen.queryByText(NOTE)).toBeNull();
  });

  it("gives a game with an unknown kickoff no mark, lists it with the upcoming, and withholds the note", async () => {
    files["/api/nfl/showdown"] = games({ "BRZ@APX": FIRST });
    at("2026-12-30T00:00:00+00:00");
    await show();
    fireEvent.change(menu(), { target: { value: showdownKey("BRZ@APX") } });
    await settle();
    expect(labels().slice(1)).toEqual(["CLD / DUN", "APX / BRZ · Started"]);
    expect(screen.queryByText(NOTE)).toBeNull();
  });

  it("marks a started game whose label is ETR's own name", async () => {
    files["/api/nfl/showdown"] = {
      ...games({ "BRZ@APX": FIRST, "DUN@CLD": FIRST }),
      players: games({ "BRZ@APX": FIRST, "DUN@CLD": FIRST }).players.map((row: Row) => (row.slate === "DUN@CLD" ? { ...row, team: "CLD" } : row)),
    };
    at("2026-12-26T22:00:00+00:00");
    await show();
    expect(labels().slice(1)).toEqual(["APX / BRZ · Started", "DUN@CLD · Started"]);
    cleanup();
    onPhone();
    await show();
    expect(labels().slice(1)).toEqual(["APX / BRZ · Started", "DUN@CLD · Started"]);
  });

  it("marks nothing in older data without kickoff times", async () => {
    files["/api/nfl/showdown"] = games({});
    at("2026-12-30T00:00:00+00:00");
    await show();
    fireEvent.change(menu(), { target: { value: showdownKey("BRZ@APX") } });
    await settle();
    expect(labels().slice(1)).toEqual(["APX / BRZ", "CLD / DUN"]);
    expect(screen.queryByText(NOTE)).toBeNull();
  });

  it("picks up a kickoff on an open page, without changing the slate", async () => {
    at("2026-12-26T21:29:30+00:00");
    await show();
    fireEvent.change(menu(), { target: { value: showdownKey("BRZ@APX") } });
    await settle();
    expect(labels()[1]).toBe("APX / BRZ · Sat 4:30 PM ET");
    await act(async () => { vi.advanceTimersByTime(60_000); });
    expect(labels().slice(1)).toEqual(["CLD / DUN · Sun 1:00 PM ET", "APX / BRZ · Started"]);
    expect(menu().value).toBe(showdownKey("BRZ@APX"));
  });

  it("keeps the clock still while the view is hidden, and reads it again when shown", async () => {
    at("2026-12-26T21:29:30+00:00");
    const { rerender } = render(<NflView active={false} />);
    await settle();
    await act(async () => { vi.advanceTimersByTime(60_000); });
    expect(labels().slice(1)).toEqual(["APX / BRZ · Sat 4:30 PM ET", "CLD / DUN · Sun 1:00 PM ET"]);
    rerender(<NflView active />);
    expect(labels().slice(1)).toEqual(["CLD / DUN · Sun 1:00 PM ET", "APX / BRZ · Started"]);
  });
});
