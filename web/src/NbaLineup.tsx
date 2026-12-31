import { SLOTS, type LineupPick, type Player } from "./model";
import { isEdited, optionalColumns, spansDays, tipoffText, valueOf } from "./nba";
import { TipoffTime, TopChip } from "./NbaPlayer";
import { PlayerPanel, type RowEditor } from "./PlayerPanel";
import type { ShareSport } from "./share-card";
import type { TopLineups } from "./snapshot";
import { LineupLayout, type LineupLayoutProps } from "./LineupLayout";
import { LineupTable } from "./LineupTable";
import type { LineupSession } from "./useLineupSession";

type Props = Omit<LineupLayoutProps, "session" | "roster" | "slots" | "sport"> & {
  session: LineupLayoutProps["session"] & Pick<LineupSession, "source">;
  top?: TopLineups;
  editor: RowEditor;
};

/** Whether the page and the shared image name each tip-off's day. */
const poolSpansDays = (pool: ReadonlyMap<string, Player>) => spansDays([...pool.values()]);

/** What an NBA lineup's shared image adds. Whether a time names its day is decided from the whole pool. */
function nbaShare(pool: ReadonlyMap<string, Player>): ShareSport {
  const days = poolSpansDays(pool);
  return {
    name: "NBA",
    row: ({ player: { positions, team, tipoff, ownership } }) => ({
      sub: positions.length > 1 ? [positions.join("/"), team] : [team], time: tipoffText(tipoff, { days, short: true }), ownership,
    }),
  };
}

export function NbaLineup(props: Props) {
  return <LineupLayout {...props} sport={nbaShare(props.session.source)} slots={SLOTS} roster={(picks) => <Roster {...props} picks={picks} />} />;
}

/** What an NBA row shows beyond its player, the same on both lists. Columns are decided from the whole pool. */
export function nbaRowParts(pool: ReadonlyMap<string, Player>, top?: TopLineups, chip = true) {
  const { minutes: showMinutes, ownership: showOwnership } = optionalColumns([...pool.values()]);
  const days = poolSpansDays(pool);
  return {
    ownHead: showOwnership ? "" : null,
    underHead: showMinutes ? "min" : "",
    row: (player: Player) => {
      const value = valueOf(player);
      return {
        player, held: player, position: player.positions[0],
        edited: isEdited(player, pool.get(player.id)!),
        sub: <>
          <span className={player.positions.length > 1 ? undefined : "sr-only"}>{player.positions.join("/")}</span>{" "}
          <span>{player.team}<TipoffTime player={player} days={days} short separator=" " /></span>
          {chip && <> <TopChip id={player.id} top={top} /></>}
        </>,
        value: value === undefined ? "–" : value.toFixed(2),
        own: player.ownership === undefined ? "–" : `${player.ownership.toFixed(1)}%`,
        under: showMinutes ? `${player.minutes} min` : undefined,
      };
    },
  };
}

function Roster({ picks, session: { builtIn, source }, viewing, top, editor: { open, onOpen, actions } }: Props & { picks: LineupPick[] }) {
  const { ownHead, underHead, row } = nbaRowParts(source, top);
  const builtInIds = new Set(builtIn.map(({ player }) => player.id));
  return <LineupTable label={`${viewing === "mine" ? "Mine" : "Built-in"} lineup`} own={ownHead} under={underHead} open={open} onOpen={onOpen}
    rows={picks.map(({ slot, player }) => ({
      ...row(player), slot,
      isNew: viewing === "mine" && !builtInIds.has(player.id),
      panel: <PlayerPanel player={player} source={source.get(player.id)!} top={top} actions={actions} unedited="as published" />,
    }))} />;
}
