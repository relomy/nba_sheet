import { describe, expect, it } from "vitest";
import fixture from "../fixtures/synthetic-etr-status.json";
import { hasNewer, nflFreshness, oldDataWarning, projectionsText, readFreshness, type Freshness } from "./etr-freshness";
import { parseEtrStatus, type EtrCheck } from "./etr-status";

const NOW = Date.parse("2026-12-29T23:08:00Z");
const status = parseEtrStatus(fixture);
const nba = status.nba!;
const read = (check?: Partial<EtrCheck>, now = NOW, source: Partial<Freshness> = {}) =>
  readFreshness({ kind: "etr", time: "2026-12-29T21:12:00Z", check: check && { ...nba, ...check }, ...source }, now);
const line = (reading: ReturnType<typeof read>) => [reading.state, reading.age, reading.detail];
const rows = (reading: ReturnType<typeof read>) => reading.rows.map(({ mark, value }) => [mark, value]);

describe("the freshness line and timeline", () => {
  it("is up to date when the check saw nothing newer", () => {
    expect(line(read({}))).toEqual(["ok", "ETR 1h ago", "checked 3m"]);
    expect(rows(read({}))).toEqual([
      ["data", "4:12 PM ET"],
      ["ok", "6:05 PM ET"],
      ["next", "about 6:10 PM ET"],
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
    expect(read({}, later).rows[1]).toMatchObject({ mark: "warn" });
    expect(read({}, Date.parse(nba.overdueAt!)).state).toBe("ok");
  });

  it.each([{ checks: "paused" as const }, { lastResult: "failed" as const }])("is failing with %o, ahead of a newer update", (change) => {
    const reading = read({ ...change, updatedAt: "2026-12-29T22:00:00Z" });
    expect(line(reading)).toEqual(["failing", "ETR 1h ago", "not checked for 3m"]);
    expect(rows(reading)[1]).toEqual(["warn", "6:05 PM ET"]);
  });

  it("says a later ETR update was found, comparing instants rather than text", () => {
    expect(line(read({ updatedAt: "2026-12-29T22:00:00+00:00", checks: "closed" }))).toEqual(["waiting", "ETR 1h ago", "update on the way"]);
    expect(read({ updatedAt: "2026-12-29T16:12:00-05:00" }).state).toBe("ok");
    expect(read({ updatedAt: "2026-12-29T20:00:00+00:00" }).state).toBe("ok");
  });

  it("gives no tick and no verdict when the check can't tell what it saw", () => {
    const reading = read({ updatedAt: null });
    expect(line(reading)).toEqual(["checked", "ETR 1h ago", "checked 3m"]);
    expect(reading.rows[1]).toMatchObject({ mark: "data" });
  });

  it("compares a Mini slate's checks with its file's time, not its own list's", () => {
    const source: Freshness = { kind: "etr", time: "2026-12-29T18:00:00Z", fileTime: "2026-12-29T21:12:00Z", check: nba };
    expect(hasNewer(source)).toBe(false);
    expect(readFreshness(source, NOW).age).toBe("ETR 5h ago");
  });

  it.each([
    ["a check that saw nothing newer", "2026-12-29T21:12:00Z", "ok"],
    ["a check that couldn't tell", null, "data"],
  ])("marks a closed window after %s", (_case, updatedAt, mark) => {
    expect(read({ checks: "closed", updatedAt }).rows[1]).toMatchObject({ mark });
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

  describe.each([
    ["main", "etr_updated_at", "ETR 11d ago", "checked 3m", "about 6:30 PM ET"],
    ["mini", "etr_updated_at", "ETR 3h ago", "checked 3h", "about 7:30 PM ET"],
    ["showdown", "fetched_at", "Changed 3h ago", "checked 20m", "about 6:18 PM ET"],
  ] as const)("NFL %s between its checks", (name, timeKind, age, detail, nextValue) => {
    const check = status[name]!;
    const time = (name === "showdown" ? check.changedAt : check.updatedAt)!;
    const nfl = (change: Partial<EtrCheck> = {}, now = NOW) => readFreshness(nflFreshness({ time, timeKind }, { ...check, ...change }), now);

    it("reads as up to date, with the next check in the details", () => {
      expect(check.checks).toBe("closed");
      expect(line(nfl())).toEqual(["ok", age, detail]);
      expect(nfl().rows[1]).toMatchObject({ mark: "ok" });
      expect(nfl().rows[2]!.value).toBe(nextValue);
    });

    it("gives no tick when the check couldn't tell", () => {
      const reading = nfl({ updatedAt: null, changedAt: null });
      expect([reading.state, reading.detail]).toEqual(["checked", detail]);
      expect(reading.rows[1]!.mark).toBe("data");
    });

    it("says when checks resume once that is over six days off", () => {
      // Six ET days on from Tuesday the 29th is Monday the 4th.
      expect(nfl({ nextCheckAt: "2027-01-04T17:00:00Z" }).state).toBe("ok");
      expect(nfl({ nextCheckAt: "2027-01-05T17:00:00Z" }).detail).toBe("checks resume Jan 5");
      expect(nfl({ nextCheckAt: null }).detail).toBe("checks resume next game day");
    });

    it("still puts overdue, failing and a newer update first", () => {
      expect(nfl({}, Date.parse("2026-12-29T23:26:00Z")).state).toBe("overdue");
      expect(nfl({ lastResult: "failed" }).state).toBe("failing");
      const later = new Date(Date.parse(time) + 60_000).toISOString();
      expect(nfl({ updatedAt: later, changedAt: later }).state).toBe("waiting");
    });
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
    expect(reading.state).toBe(changedAt && changedAt > time ? "waiting" : changedAt ? "ok" : "checked");
  });

  it("dates a time from another day", () => {
    expect(read(undefined, NOW, { time: "2026-12-28T21:12:00Z" }).rows[0]!.value).toBe("Mon 4:12 PM ET");
    expect(read(undefined, NOW, { time: "2026-12-01T21:12:00Z" }).rows[0]!.value).toBe("Dec 1, 4:12 PM ET");
  });
});

describe("newer data than what is on screen", () => {
  const newer = { updatedAt: "2026-12-29T22:00:00Z" };
  const held = { time: newer.updatedAt, name: "lineup", load: () => {} };
  const seen = (minutes: number) => ({ ...newer, seenAt: NOW - minutes * 60_000 });
  const titles = (reading: ReturnType<typeof read>) => reading.rows.map(({ title }) => title);

  it("is on the way until the page holds it, newest row first", () => {
    const reading = read(seen(29));
    expect(line(reading)).toEqual(["waiting", "ETR 1h ago", "update on the way"]);
    expect(titles(reading)).toEqual(["New from ETR", "On screen", "Last checked", "Next check"]);
    expect(reading.rows[0]).toMatchObject({ value: "5:00 PM ET", load: undefined });
    expect(reading.rows[0]!.note).toContain("no refresh needed");
  });

  it("is delayed, and amber, after 30 minutes unpublished, however old ETR's own time is", () => {
    const reading = read(seen(30));
    expect(line(reading)).toEqual(["delayed", "ETR 1h ago", "update delayed"]);
    expect(reading.rows[0]!.mark).toBe("warn");
    expect(read(seen(0)).state).toBe("waiting");
  });

  it.each([["the status", { check: { heldAt: NOW - 60_000 } }], ["the data", { source: { dataHeldAt: NOW - 60_000 } }]])(
    "isn't judged delayed before %s has been read again after a return", (_case, { check, source }: { check?: Partial<EtrCheck>; source?: Partial<Freshness> }) => {
      expect(read({ ...seen(30), ...check }, NOW, source).state).toBe("waiting");
    });

  it("is ready once held, offering it, even when it had been delayed", () => {
    const reading = read(seen(45), NOW, { held });
    expect(line(reading)).toEqual(["ready", "ETR 1h ago", "update ready"]);
    expect(reading.rows[0]!.load!.label).toBe("Load the newer lineup");
  });

  const older = { ...held, time: "2026-12-29T21:30:00Z" };

  it.each([["waiting", 1], ["delayed", 45]])("offers the held version though the check saw a newer one, instead of %s", (_state, minutes) => {
    const reading = read(seen(minutes), NOW, { held: older });
    expect(reading.state).toBe("ready");
    expect(reading.rows[0]).toMatchObject({ title: "New from ETR", value: "4:30 PM ET" });
    expect(reading.rows[0]!.load).toBeDefined();
  });

  it.each([["failing", { lastResult: "failed" as const }], ["overdue", { overdueAt: "2026-12-29T23:00:00Z" }]])(
    "shows the held version's time beside Load while %s", (state, check) => {
      const reading = read({ ...newer, ...check }, NOW, { held: older });
      expect(reading.state).toBe(state);
      expect(reading.rows[0]!.value).toBe("4:30 PM ET");
    });

  it.each(["lineup", "projections"])("doesn't call a %s rebuilt on the same ETR time new from ETR", (name) => {
    const reading = read({}, NOW, { held: { ...held, name, time: "2026-12-29T21:12:00Z" } });
    expect(titles(reading)[0]).toBe(`Updated ${name}`);
  });

  it("is ready when the page holds newer data the status hasn't caught up with, or there is no status", () => {
    expect(read({}, NOW, { held }).state).toBe("ready");
    const bare = read(undefined, NOW, { held });
    expect(line(bare)).toEqual(["ready", "ETR 1h ago", "update ready"]);
    expect(titles(bare)).toEqual(["New from ETR", "On screen"]);
  });

  it("leaves failing and overdue first, naming newer data only when it can be loaded", () => {
    expect(titles(read({ ...newer, lastResult: "failed" }))).not.toContain("New from ETR");
    const reading = read({ ...newer, lastResult: "failed" }, NOW, { held });
    expect(reading.state).toBe("failing");
    expect(reading.rows[0]!.load).toBeDefined();
  });

  it("words Showdown's row as a change, not an ETR update", () => {
    const reading = readFreshness({ kind: "fetched", time: "2026-12-29T20:08:00Z", check: { ...nba, updatedAt: null, changedAt: "2026-12-29T22:00:00Z" } }, NOW);
    expect(titles(reading)[0]).toBe("Changed again");
  });

  it("says a due check may come any minute until it is overdue", () => {
    const next = (now: number) => read({}, now).rows.at(-1)!.value;
    expect(next(Date.parse(nba.nextCheckAt!) + 60_000)).toBe("any minute");
    expect(next(Date.parse(nba.overdueAt!) + 60_000)).toBe("was due 6:10 PM ET");
  });
});

describe("the old data warning", () => {
  it("is for data over a day old or ahead of the device's clock, and nothing sooner", () => {
    expect(oldDataWarning("2026-12-29T00:00:00Z", NOW)).toBeNull();
    expect(oldDataWarning("2026-12-28T00:00:00Z", NOW)?.tone).toBe("bad");
    expect(oldDataWarning("2026-12-30T00:00:00Z", NOW)?.tone).toBe("warn");
  });
});

describe("the time on a shared image", () => {
  it.each(["Asia/Tokyo", "America/Los_Angeles"])("is ET for someone in %s", (zone) => {
    const before = process.env.TZ;
    process.env.TZ = zone;
    try {
      expect(new Date("2026-12-30T23:41:00Z").getHours()).not.toBe(18);
      expect(projectionsText({ kind: "etr", time: "2026-12-30T23:41:00Z" })).toBe("Projections updated Dec 30, 6:41 PM ET");
      expect(projectionsText({ kind: "other", time: "2026-07-01T03:05:00Z" })).toBe("Projections updated Jun 30, 11:05 PM ET");
    } finally {
      if (before === undefined) delete process.env.TZ; else process.env.TZ = before;
    }
  });

  it("says fetched where the source has no update time, and nothing without a time", () => {
    expect(projectionsText(nflFreshness({ time: "2026-12-30T23:41:00Z", timeKind: "fetched_at" }))).toBe("Projections fetched Dec 30, 6:41 PM ET");
    for (const time of ["", "soon"]) expect(projectionsText({ kind: "etr", time })).toBeUndefined();
  });
});
