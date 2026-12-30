import { describe, expect, it } from "vitest";
import fixture from "../fixtures/synthetic-etr-status.json";
import { parseEtrStatus } from "./etr-status";

const nba = parseEtrStatus(fixture).nba!;

describe("the status file", () => {
  it("leaves out an entry it can't read", () => {
    expect(Object.keys(parseEtrStatus({ version: 1, sources: { nba: { ...nba, checks: "sometimes" }, main: nba, mini: {} } }))).toEqual(["main"]);
  });

  it("refuses another version", () => {
    expect(() => parseEtrStatus({ version: 2, sources: {} })).toThrow("The ETR status is not in a format this page can read.");
  });
});
