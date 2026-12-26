import { Fragment } from "react";
import { ChevronDown } from "lucide-react";
import type { LineupPick } from "./model";
import { PlayerPanel, StateMark, type RowEditor } from "./NbaPlayer";
import { formatNfl, ownershipAllZero } from "./nfl";
import type { NflSlate } from "./nfl-lineup";
import { oneDecimal, salaryText } from "./nfl-view-model";
import { kickoffStyle, Matchup } from "./NflCell";
import { isEdited } from "./nba";
import { OutList } from "./LineupLayout";
import { PlayerName, shortName } from "./table-parts";
import type { LineupSession } from "./useLineupSession";

type Props = {
  slate: NflSlate;
  picks: LineupPick[];
  session: Pick<LineupSession, "players" | "source" | "builtIn">;
  mine: boolean;
  phone: boolean;
  editor: RowEditor;
};

/** Which player is captain, as far as `player`'s panel is concerned. */
export const showdownPanel = (slate: NflSlate, players: LineupSession["players"], id: string) =>
  (slate.contest === "nfl-showdown" ? { otherCaptain: players.find((player) => player.captain && player.id !== id)?.name ?? null } : undefined);

export function NflRoster({ slate, picks, session: { players, source, builtIn }, mine, phone, editor: { open, onOpen, actions } }: Props) {
  const showdown = slate.contest === "nfl-showdown";
  const showOwnership = !showdown || !ownershipAllZero(slate.rows);
  const rowOf = new Map(slate.players.map((player, index) => [player.id, slate.rows[index]]));
  const current = new Map(players.map((player) => [player.id, player]));
  const builtInIds = new Set(builtIn.map(({ player }) => player.id));
  const ids = new Set(picks.map(({ player }) => player.id));
  const out = mine ? builtIn.filter(({ player }) => !ids.has(player.id)) : [];
  const columns = showOwnership ? 5 : 4;
  const kickoff = kickoffStyle(slate.rows, phone, showdown);
  const mini = slate.source === "mini";
  // The ownership columns: Main's two fields, Showdown's total and captain, or the other classic slates' single one.
  const [ownKey, secondOwnKey]: [string, string | null] = showdown ? ["total_own", "cpt_own"] : mini ? ["own", null] : ["small_own", "large_own"];
  return <>
    {!phone && <div className="nba-legend nba-keyrow"><span>Select a player to edit</span></div>}
    <table className={`sheet-table nba-table nba-roster nfl-roster${showdown ? "" : " nfl-roster-main"}`} aria-label={`${mine ? "Mine" : "Built-in"} lineup`}>
      <thead><tr>
        <th scope="col" className="sheet-text nba-col-slot">Slot</th>
        <th scope="col" className="sheet-who">Player</th>
        <th scope="col" className="nba-col-salary">Salary<small>/$1K</small></th>
        <th scope="col" className="nba-col-proj">Proj<small>ceil</small></th>
        {showOwnership && <th scope="col" className="nba-col-own">Own{!mini && <small>{showdown ? "CPT" : "large"}</small>}</th>}
      </tr></thead>
      <tbody>{picks.map(({ slot, player }) => {
        // `player` holds the slot's numbers; `held` holds the user's own choices about them.
        const held = current.get(player.id)!;
        const row = rowOf.get(player.id)!;
        const captain = slot === "CPT";
        const edited = isEdited(held, source.get(player.id)!);
        const isNew = mine && builtIn.length > 0 && !builtInIds.has(player.id);
        const isOpen = open === player.id;
        const key = `nfl-slot-${player.id}`;
        return <Fragment key={player.id}>
          <tr className={`nba-row ${captain ? "nfl-cpt" : ""} ${held.excluded ? "nba-excluded" : ""} ${isOpen ? "nba-open" : ""}`} onClick={() => onOpen(isOpen ? null : player.id)}>
            <td className="sheet-text nba-col-slot">{slot}</td>
            <td className="sheet-who">
              <button type="button" className="nba-name-button" aria-expanded={isOpen} aria-label={`Edit ${player.name}`} aria-describedby={key}>
                <span className="nba-name"><StateMark player={held} /><PlayerName name={player.name} shorten={row.position !== "DST"} /><ChevronDown size={14} className="nba-chevron" aria-hidden="true" />
                  {isNew && <em className="nba-new">New</em>}</span>
                <small id={key}><span className="sheet-pos" data-pos={row.position}>{row.position}</span><Matchup row={row} kickoff={kickoff} />
                  {held.excluded && <em className="nba-tag">Excluded</em>}
                  {held.locked && !held.captain && <span className="sr-only"> Locked</span>}
                  {isNew && <span className="sr-only"> New</span>}</small>
              </button>
            </td>
            <td>{salaryText(player.salary)}<small><span className="sr-only">Points per $1K </span>{(player.projection / (player.salary / 1000)).toFixed(2)}</small></td>
            <td><span className={edited ? "nba-edited" : undefined}>{oneDecimal(player.projection)}{edited && <span className="sr-only"> edited</span>}</span>
              <small>{captain ? "1.5×" : formatNfl(row.ceiling, "number")}</small></td>
            {showOwnership && <td>{formatNfl(row[ownKey], "percent")}{secondOwnKey && <small>{formatNfl(row[secondOwnKey], "percent")}</small>}</td>}
          </tr>
          {isOpen && <tr className="nba-panel-row"><td colSpan={columns}><PlayerPanel player={held} source={source.get(player.id)!} actions={actions} showdown={showdownPanel(slate, players, player.id)} /></td></tr>}
        </Fragment>;
      })}</tbody>
    </table>
    <OutList names={out.map(({ player }) => {
      const short = player.positions[0] !== "DST" && shortName(player.name);
      return short ? <><span aria-hidden="true">{short.initial}. {short.rest}</span><span className="sr-only">{player.name}</span></> : player.name;
    })} />
  </>;
}
