import type { Freshness } from "./etr-freshness";
import type { NflFile } from "./nfl";
import type { NflSlate } from "./nfl-lineup";
import { SlateDetails } from "./SlateDetails";

export type NflStamp = Pick<NflFile, "time" | "timeKind">;

export function NflSlateDetails({ slate, fresh, example, leftOut, asked, onAsked, open, onToggle }: {
  slate: NflSlate; fresh: Freshness; example: boolean; leftOut: boolean; asked: boolean; onAsked: () => void; open: boolean; onToggle: (open: boolean) => void;
}) {
  const facts: [string, string][] = [
    ["Slate", slate.contest === "nfl-showdown" ? `Showdown · ${slate.label}` : slate.label],
    ["Source", example ? "Example data" : "ETR"],
    ["Pool size", `${slate.players.length} players`],
  ];
  const ranges = slate.rows.some((row) => typeof row.floor === "number" && typeof row.ceiling === "number");
  return <SlateDetails sport="NFL" facts={facts} fresh={fresh} asked={asked} onAsked={onAsked} ranges={ranges} captains={slate.contest === "nfl-showdown"} leftOut={leftOut} open={open} onToggle={onToggle} />;
}
