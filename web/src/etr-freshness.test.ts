import { describe, expect, it } from "vitest";
import fixture from "../fixtures/synthetic-etr-status.json";
import { hasNewer, oldDataWarning, readFreshness, type Freshness } from "./etr-freshness";
import { parseEtrStatus, type EtrCheck } from "./etr-status";

const NOW = Date.parse("2026-12-29T23:08:00Z");
const nba = parseEtrStatus(fixture).nba!;
const read = (check?: Partial<EtrCheck>, now = NOW, source: Partial<Freshness> = {}) =>
  readFreshness({ kind: "etr", time: "2026-12-29T21:12:00Z", check: check && { ...nba, ...check }, ...source }, now);
const line = (reading: ReturnType<typeof read>) => [reading.state, reading.age, reading.detail];
const rows = (reading: ReturnType<typeof read>) => reading.rows.map(({ mark, title, note, value }) => [mark, title, note, value]);

describe("the freshness line and timeline", () => {
  it("is up to date when the check saw nothing newer", () => {
    expect(line(read({}))).toEqual(["ok", "ETR 1h ago", "checked 3m"]);
    expect(rows(read({}))).toEqual([
      ["data", "ETR updated", "The version on screen", "4:12 PM ET"],
      ["ok", "Last checked", "Nothing newer", "6:05 PM ET"],
      ["next", "Next check", undefined, "about 6:10 PM ET"],
    ]);
  });

  it("claims nothing about checks without a status or a successful check", () => {
    for (const check of [undefined, { checkedAt: null, lastResult: "failed" as const, checks: "paused" as const }]) {
      expect(line(read(check))).toEqual(["unknown", "ETR 1h ago", ""]);
      expect(rows(read(check))).toHaveLength(1);
    }
  });

  it("is overdue once now is past overdueAt, whatever else the status says", () => {
    const later = Date.parse("2026-12-29T23:53:00Z");
    expect(line(read({ checks: "closed", lastResult: "failed" }, later))).toEqual(["overdue", "ETR 2h ago", "not checked for 48m"]);
    expect(read({}, later).rows[1]).toMatchObject({ mark: "warn", note: "No check since. ETR may have a newer version." });
    expect(read({}, Date.parse(nba.overdueAt!)).state).toBe("ok");
  });

  it.each([{ checks: "paused" as const }, { lastResult: "failed" as const }])("is failing with %o, ahead of a newer version", (change) => {
    const reading = read({ ...change, updatedAt: "2026-12-29T22:00:00Z" });
    expect(line(reading)).toEqual(["failing", "ETR 1h ago", "not checked for 3m"]);
    expect(rows(reading)[1]).toEqual(["warn", "Last checked", "Later checks failed. ETR may have a newer version.", "6:05 PM ET"]);
    expect(rows(reading)[2]![1]).toBe("Next try");
  });

  it("says a later ETR update was found, comparing instants rather than text", () => {
    expect(line(read({ updatedAt: "2026-12-29T22:00:00+00:00", checks: "closed" }))).toEqual(["newer", "ETR 1h ago", "newer version found"]);
    expect(read({ updatedAt: "2026-12-29T16:12:00-05:00" }).state).toBe("ok");
    expect(read({ updatedAt: "2026-12-29T20:00:00+00:00" }).state).toBe("ok");
  });

  it("gives no tick and no verdict when the check can't tell what it saw", () => {
    const reading = read({ updatedAt: null });
    expect(line(reading)).toEqual(["checked", "ETR 1h ago", "checked 3m"]);
    expect(reading.rows[1]).toMatchObject({ mark: "data", note: undefined });
  });

  it("compares a Mini slate's checks with its file's time, not its own list's", () => {
    const source: Freshness = { kind: "etr", time: "2026-12-29T18:00:00Z", fileTime: "2026-12-29T21:12:00Z", check: nba };
    expect(hasNewer(source)).toBe(false);
    expect(readFreshness(source, NOW).age).toBe("ETR 5h ago");
  });

  it.each([
    ["a check that saw nothing newer", "2026-12-29T21:12:00Z", "ok", "Nothing newer"],
    ["a check that couldn't tell", null, "data", undefined],
  ])("marks a closed window after %s", (_case, updatedAt, mark, note) => {
    expect(read({ checks: "closed", updatedAt }).rows[1]).toMatchObject({ mark, note });
  });

  it("says when checks resume between windows", () => {
    const closed = (nextCheckAt: string | null) => read({ checks: "closed", nextCheckAt, overdueAt: null }).detail;
    expect(closed("2026-12-29T23:00:00Z")).toBe("checks resume 6 PM");
    expect(closed("2026-12-28T23:00:00Z")).toBe("checks resume Mon 6 PM");
    // Tomorrow is named even when it is under a day off.
    expect(closed("2026-12-30T23:00:00Z")).toBe("checks resume Wed 6 PM");
    expect(closed("2027-01-04T17:30:00Z")).toBe("checks resume Mon 12:30 PM");
    expect(closed("2027-01-05T17:00:00Z")).toBe("checks resume Jan 5");
    expect(closed(null)).toBe("checks resume next game day");
    const next = (nextCheckAt: string) => read({ checks: "closed", nextCheckAt, overdueAt: null }).rows[2]!.value;
    expect(next("2027-01-04T17:30:00Z")).toBe("about Mon 12:30 PM ET");
    expect(next("2027-01-05T17:00:00Z")).toBe("about Jan 5, 12:00 PM ET");
  });

  it("claims nothing about checks when this device's clock is well behind them", () => {
    const at = (behind: number) => read({}, Date.parse(nba.checkedAt!) - behind * 60_000);
    expect(line(at(180))).toEqual(["unknown", "ETR age unknown", ""]);
    expect(at(180).rows).toHaveLength(1);
    expect(at(5).state).toBe("ok");
  });

  it.each([
    ["the last change", "2026-12-29T20:08:00Z", "2026-12-29T20:08:00Z", "Changed 3h ago"],
    ["an earlier change than a rebuilt file", "2026-12-29T22:08:00Z", "2026-12-29T20:08:00Z", "Changed 3h ago"],
    ["a later change than the file on screen", "2026-12-29T20:08:00Z", "2026-12-29T23:00:00Z", "Changed 3h ago"],
    ["no known change", "2026-12-29T20:08:00Z", null, "Fetched 3h ago"],
  ])("labels Showdown by %s", (_case, time, changedAt, age) => {
    const reading = readFreshness({ kind: "fetched", time, check: { ...nba, updatedAt: null, changedAt } }, NOW);
    expect(reading.age).toBe(age);
    expect(reading.state).toBe(changedAt && changedAt > time ? "newer" : changedAt ? "ok" : "checked");
  });

  it("dates a time from another day", () => {
    expect(read(undefined, NOW, { time: "2026-12-28T21:12:00Z" }).rows[0]!.value).toBe("Mon 4:12 PM ET");
    expect(read(undefined, NOW, { time: "2026-12-01T21:12:00Z" }).rows[0]!.value).toBe("Dec 1, 4:12 PM ET");
  });
});

describe("the old data warning", () => {
  it("is for data over a day old or ahead of the device's clock, and nothing sooner", () => {
    expect(oldDataWarning("2026-12-29T00:00:00Z", NOW)).toBeNull();
    expect(oldDataWarning("2026-12-28T00:00:00Z", NOW)?.tone).toBe("bad");
    expect(oldDataWarning("2026-12-30T00:00:00Z", NOW)?.tone).toBe("warn");
  });
});
