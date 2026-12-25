import { Fragment } from "react";
import { ChevronDown } from "lucide-react";
import type { LineupPick } from "./model";
import { isEdited, optionalColumns, spansDays } from "./nba";
import { Ownership, PlayerPanel, Positions, Salary, StateMark, TipoffTime, TopChip, TopKey, ValueText, type RowEditor } from "./NbaPlayer";
import type { TopLineups } from "./snapshot";
import { LineupLayout, OutList, type LineupLayoutProps } from "./LineupLayout";
import { PlayerName, shortName } from "./table-parts";
import type { LineupSession } from "./useLineupSession";

type Props = Omit<LineupLayoutProps, "session" | "roster"> & {
  session: LineupLayoutProps["session"] & Pick<LineupSession, "source">;
  top?: TopLineups;
  editor: RowEditor;
};

export function NbaLineup(props: Props) {
  return <LineupLayout {...props} roster={(picks) => <Roster {...props} picks={picks} />} />;
}

function Roster({ picks, session: { builtIn, source }, viewing, top, phone, editor: { open, onOpen, actions } }: Props & { picks: LineupPick[] }) {
  const { minutes: showMinutes, ownership: showOwnership } = optionalColumns([...source.values()]);
  const days = spansDays([...source.values()]);
  const builtInIds = new Set(builtIn.map(({ player }) => player.id));
  const ids = new Set(picks.map(({ player }) => player.id));
  const out = viewing === "mine" ? builtIn.filter(({ player }) => !ids.has(player.id)) : [];
  return <>
    {!phone && <div className="nba-legend nba-keyrow">{top && <TopKey top={top} />}<span>Select a player to edit</span></div>}
    <table className="sheet-table nba-table nba-roster" aria-label={`${viewing === "mine" ? "Mine" : "Built-in"} lineup`}>
      <thead><tr>
        <th scope="col" className="sheet-text nba-col-slot">Slot</th>
        <th scope="col" className="sheet-who">Player</th>
        <th scope="col" className="nba-col-salary">Salary<small>/$1K</small></th>
        <th scope="col" className="nba-col-proj">Proj{showMinutes && <small>min</small>}</th>
        {showOwnership && <th scope="col" className="nba-col-own">Own</th>}
      </tr></thead>
      <tbody>{picks.map(({ slot, player }) => {
        const original = source.get(player.id)!;
        const edited = isEdited(player, original);
        const isOpen = open === player.id;
        return <Fragment key={slot}>
          <tr className={`nba-row ${player.excluded ? "nba-excluded" : ""} ${isOpen ? "nba-open" : ""}`} onClick={() => onOpen(isOpen ? null : player.id)}>
            <td className="sheet-text nba-col-slot">{slot}</td>
            <td className="sheet-who">
              <button type="button" className="nba-name-button" aria-expanded={isOpen} aria-label={`Edit ${player.name}`} aria-describedby={`nba-slot-${slot}`}>
                <span className="nba-name"><StateMark player={player} /><PlayerName name={player.name} /><ChevronDown size={14} className="nba-chevron" aria-hidden="true" />
                  {viewing === "mine" && !builtInIds.has(player.id) && <em className="nba-new">New</em>}</span>
                <small id={`nba-slot-${slot}`} className="nba-sub"><Positions player={player} /> {player.team}<TipoffTime player={player} days={days} short={phone} /> {player.excluded ? <em className="nba-tag">Excluded</em> : <TopChip id={player.id} top={top} />}
                  {player.locked && <span className="sr-only"> Locked</span>}
                  {viewing === "mine" && !builtInIds.has(player.id) && <span className="sr-only"> New</span>}</small>
              </button>
            </td>
            <td><Salary value={player.salary} /><small><ValueText player={player} /></small></td>
            <td><span className={edited ? "nba-edited" : undefined}>{player.projection.toFixed(1)}{edited && <span className="sr-only"> edited</span>}</span>{showMinutes && <small>{player.minutes} min</small>}</td>
            {showOwnership && <td><Ownership player={player} /></td>}
          </tr>
          {isOpen && <tr className="nba-panel-row"><td colSpan={showOwnership ? 5 : 4}><PlayerPanel player={player} source={original} top={top} actions={actions} /></td></tr>}
        </Fragment>;
      })}</tbody>
    </table>
    {phone && top && <div className="nba-legend nba-keybelow"><TopKey top={top} /></div>}
    <OutList names={out.map(({ player }) => {
      const short = shortName(player.name);
      return short ? <><span aria-hidden="true">{short.initial}. {short.rest}</span><span className="sr-only">{player.name}</span></> : player.name;
    })} />
  </>;
}
