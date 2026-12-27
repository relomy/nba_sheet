import { SLOTS, type LineupPick } from "./model";
import { isEdited, optionalColumns, spansDays, valueOf } from "./nba";
import { PlayerPanel, TipoffTime, TopChip, type RowEditor } from "./NbaPlayer";
import type { TopLineups } from "./snapshot";
import { LineupLayout, type LineupLayoutProps } from "./LineupLayout";
import { LineupTable } from "./LineupTable";
import type { LineupSession } from "./useLineupSession";

type Props = Omit<LineupLayoutProps, "session" | "roster" | "slots"> & {
  session: LineupLayoutProps["session"] & Pick<LineupSession, "source">;
  top?: TopLineups;
  editor: RowEditor;
};

export function NbaLineup(props: Props) {
  return <LineupLayout {...props} slots={SLOTS} roster={(picks) => <Roster {...props} picks={picks} />} />;
}

function Roster({ picks, session: { builtIn, source }, viewing, top, editor: { open, onOpen, actions } }: Props & { picks: LineupPick[] }) {
  const { minutes: showMinutes, ownership: showOwnership } = optionalColumns([...source.values()]);
  const days = spansDays([...source.values()]);
  const builtInIds = new Set(builtIn.map(({ player }) => player.id));
  return <LineupTable label={`${viewing === "mine" ? "Mine" : "Built-in"} lineup`} own={showOwnership ? "" : null} under={showMinutes ? "min" : ""} open={open} onOpen={onOpen}
    rows={picks.map(({ slot, player }) => {
      const original = source.get(player.id)!;
      const value = valueOf(player);
      const several = player.positions.length > 1;
      return {
        slot, player, held: player, position: player.positions[0],
        isNew: viewing === "mine" && !builtInIds.has(player.id),
        edited: isEdited(player, original),
        sub: <>
          <span className={several ? undefined : "sr-only"}>{player.positions.join("/")}</span>{" "}
          <span>{player.team}<TipoffTime player={player} days={days} short separator=" " /></span>{" "}
          <TopChip id={player.id} top={top} />
        </>,
        value: value === undefined ? "–" : value.toFixed(2),
        own: player.ownership === undefined ? "–" : `${player.ownership.toFixed(1)}%`,
        under: showMinutes ? `${player.minutes} min` : undefined,
        panel: <PlayerPanel player={player} source={original} top={top} actions={actions} />,
      };
    })} />;
}
