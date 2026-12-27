import type { LineupPick } from "./model";
import { PlayerPanel, type RowEditor } from "./NbaPlayer";
import { formatNfl, ownershipAllZero, type NflValue } from "./nfl";
import type { NflSlate } from "./nfl-lineup";
import { kickoffStyle, Matchup } from "./NflCell";
import { isEdited } from "./nba";
import { LineupTable } from "./LineupTable";
import type { LineupSession } from "./useLineupSession";

type Props = {
  slate: NflSlate;
  picks: LineupPick[];
  session: Pick<LineupSession, "players" | "source" | "builtIn">;
  mine: boolean;
  editor: RowEditor;
};

/** Which player is captain, as far as `player`'s panel is concerned. */
export const showdownPanel = (slate: NflSlate, players: LineupSession["players"], id: string) =>
  (slate.contest === "nfl-showdown" ? { otherCaptain: players.find((player) => player.captain && player.id !== id)?.name ?? null } : undefined);

const finite = (value: NflValue | undefined): value is number => typeof value === "number" && Number.isFinite(value);

export function NflRoster({ slate, picks, session: { players, source, builtIn }, mine, editor: { open, onOpen, actions } }: Props) {
  const showdown = slate.contest === "nfl-showdown";
  const showOwnership = !showdown || !ownershipAllZero(slate.rows);
  const rowOf = new Map(slate.players.map((player, index) => [player.id, slate.rows[index]]));
  const current = new Map(players.map((player) => [player.id, player]));
  const builtInIds = new Set(builtIn.map(({ player }) => player.id));
  const kickoff = kickoffStyle(slate.rows, true, showdown);
  const mini = slate.source === "mini";
  // The ownership columns: Main's two fields, Showdown's total and captain, or the other classic slates' single one.
  const [ownKey, secondOwnKey]: [string, string | null] = showdown ? ["total_own", "cpt_own"] : mini ? ["own", null] : ["small_own", "large_own"];
  // One scale for every row's bar, so ranges compare across the lineup.
  const scale = Math.max(0, ...slate.rows.map((row) => (finite(row.ceiling) ? row.ceiling : 0)));
  return <LineupTable label={`${mine ? "Mine" : "Built-in"} lineup`} className={`nfl-roster${showdown ? "" : " nfl-roster-main"}`}
    own={showOwnership ? (mini ? "" : showdown ? "CPT" : "large") : null} under="ceiling" open={open} onOpen={onOpen}
    rows={picks.map(({ slot, player }) => {
      // `player` holds the slot's numbers; `held` holds the user's own choices about them.
      const held = current.get(player.id)!;
      const row = rowOf.get(player.id)!;
      return {
        slot, player, held, position: String(row.position ?? ""),
        shorten: row.position !== "DST",
        isNew: mine && builtIn.length > 0 && !builtInIds.has(player.id),
        edited: isEdited(held, source.get(player.id)!),
        sub: <><span className="sr-only">{row.position} </span><Matchup row={row} kickoff={kickoff} separator=" " /></>,
        value: (player.projection / (player.salary / 1000)).toFixed(2),
        own: <>{formatNfl(row[ownKey], "percent")}{secondOwnKey && <small>{formatNfl(row[secondOwnKey], "percent")}</small>}</>,
        under: slot === "CPT" ? "1.5×" : formatNfl(row.ceiling, "number"),
        range: finite(row.floor) && finite(row.ceiling) && scale > 0 ? { floor: row.floor, ceiling: row.ceiling, scale } : undefined,
        panel: <PlayerPanel player={held} source={source.get(player.id)!} actions={actions} showdown={showdownPanel(slate, players, player.id)} />,
      };
    })} />;
}
