import type { LineupPick } from "./model";
import { PlayerPanel, type RowEditor } from "./PlayerPanel";
import { formatNfl, ownershipAllZero, type NflPlayer, type NflValue } from "./nfl";
import type { NflSlate } from "./nfl-lineup";
import { kickoffStyle, Matchup } from "./NflCell";
import { isEdited } from "./nba";
import { OWNERS } from "./nfl-columns";
import type { ShareSport } from "./share-card";
import { matchup } from "./nfl-view-model";
import { LineupTable } from "./LineupTable";
import type { LineupSession } from "./useLineupSession";

type Props = {
  slate: NflSlate;
  picks: LineupPick[];
  session: Pick<LineupSession, "players" | "source" | "builtIn">;
  mine: boolean;
  editor: RowEditor;
};

const finite = (value: NflValue | undefined): value is number => typeof value === "number" && Number.isFinite(value);

export const ownership = (value: NflValue | undefined) => formatNfl(value, "percent") || "–";

/** What an NFL row shows beyond its player: the matchup, the ownership and the range, the same on both lists. */
export function nflRowParts(slate: NflSlate) {
  const showdown = slate.contest === "nfl-showdown";
  const showOwnership = !showdown || !ownershipAllZero(slate.rows);
  const kickoff = kickoffStyle(slate.rows, showdown);
  const mini = slate.source === "mini";
  const [ownKey, secondOwnKey] = OWNERS[slate.source].map(([key]) => key);
  // One scale for every row's bar, so ranges compare across the rows.
  const scale = Math.max(0, ...slate.rows.map((row) => (finite(row.ceiling) ? row.ceiling : 0)));
  return {
    ownHead: showOwnership ? (mini ? "" : showdown ? "CPT" : "large") : null,
    row: (row: NflPlayer) => ({
      position: String(row.position ?? ""),
      shorten: row.position !== "DST",
      sub: <><span className="sr-only">{row.position} </span><Matchup row={row} kickoff={kickoff} separator=" " /></>,
      own: <>{ownership(row[ownKey])}{secondOwnKey && <small>{ownership(row[secondOwnKey])}</small>}</>,
      range: finite(row.floor) && finite(row.ceiling) && scale > 0 ? { floor: row.floor, ceiling: row.ceiling, scale } : undefined,
    }),
  };
}

/** What an NFL lineup's shared image adds: the matchup, and ETR's first ownership figure where the slate has one. */
export function nflShare(slate: NflSlate): ShareSport {
  const rowOf = new Map(slate.players.map((player, index) => [player.id, slate.rows[index]]));
  const key = nflRowParts(slate).ownHead === null ? null : OWNERS[slate.source][0][0];
  return {
    name: "NFL",
    row: ({ slot, player: { id, positions: [position] } }) => {
      const row = rowOf.get(id)!;
      const own = key === null ? undefined : row[key];
      // A slot any position can fill doesn't say which one did.
      return { sub: [...(position && position !== slot ? [position] : []), matchup(row)], ownership: finite(own) ? own : undefined };
    },
  };
}

export function NflRoster({ slate, picks, session: { players, source, builtIn }, mine, editor: { open, onOpen, actions } }: Props) {
  const rowOf = new Map(slate.players.map((player, index) => [player.id, slate.rows[index]]));
  const current = new Map(players.map((player) => [player.id, player]));
  const builtInIds = new Set(builtIn.map(({ player }) => player.id));
  const { ownHead, row: partsOf } = nflRowParts(slate);
  return <LineupTable label={`${mine ? "Mine" : "Built-in"} lineup`} className={`nfl-roster${slate.contest === "nfl-showdown" ? "" : " nfl-roster-main"}`}
    own={ownHead} under="ceiling" open={open} onOpen={onOpen}
    rows={picks.map(({ slot, player }) => {
      // `player` holds the slot's numbers; `held` holds the user's own choices about them.
      const held = current.get(player.id)!;
      const row = rowOf.get(player.id)!;
      return {
        ...partsOf(row), slot, player, held,
        isNew: mine && builtIn.length > 0 && !builtInIds.has(player.id),
        edited: isEdited(held, source.get(player.id)!),
        value: (player.projection / (player.salary / 1000)).toFixed(2),
        under: slot === "CPT" ? "1.5×" : formatNfl(row.ceiling, "number"),
        panel: <PlayerPanel player={held} source={source.get(player.id)!} actions={actions} unedited="from ETR" showdown={slate.contest === "nfl-showdown"} />,
      };
    })} />;
}
