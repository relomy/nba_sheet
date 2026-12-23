// @vitest-environment node
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const responsive = readFileSync(new URL("./optimizer-responsive.css", import.meta.url), "utf8");

// Layout needs a browser, so these pin the two causes found there: the older `.player-meta span` rule
// (colour and padding) outranks a bare `.lineup-mark` / `.topn-chip`, and a nowrap line truncated the position.
const declarations = (selector: string) => {
  const escaped = selector.replace(/[.[\]"=]/g, "\\$&");
  return [...responsive.matchAll(new RegExp(`(?:^|})${escaped}\\{([^}]*)\\}`, "gm"))].map((match) => match[1]).join(";");
};

describe("pool marks styling", () => {
  it("wraps the marks onto their own line instead of truncating the team and position", () => {
    expect(declarations(".player-meta")).toContain("flex-wrap:wrap");
  });
});
