import { Fragment } from "react";
import { ChevronDown } from "lucide-react";
import { money, type LineupPick } from "./model";
import { isEdited, optionalColumns, totalPoints, totalSalary } from "./nba";
import { Ownership, PlayerPanel, Positions, Salary, StateMark, TopChip, TopKey, ValueText, type RowEditor } from "./NbaPlayer";
import type { TopLineups } from "./snapshot";
import { Segmented } from "./AppHeader";
import { PlayerName, shortName } from "./table-parts";
import type { LineupSession } from "./useLineupSession";

export type Viewing = "builtin" | "mine";
const VIEWS = [{ value: "builtin", label: "Built-in" }, { value: "mine", label: "Mine" }] as const;

type Props = {
  session: Pick<LineupSession, "builtIn" | "mine" | "comparison" | "source" | "solving" | "hasChanges">;
  viewing: Viewing;
  onViewing: (viewing: Viewing) => void;
  /** Offered beside the comparison when the change bar is not there to offer it. */
  onReset: (() => void) | null;
  salaryCap: number;
  top?: TopLineups;
  phone: boolean;
  editor: RowEditor;
  onCopy: (picks: LineupPick[]) => void;
  onExport: (picks: LineupPick[]) => void;
  status: React.ReactNode;
  onChoosePlayers: () => void;
  details: React.ReactNode;
};

export function NbaLineup(props: Props) {
  const { session, viewing, phone, salaryCap, details, onReset } = props;
  const { builtIn, mine, comparison, solving, hasChanges } = session;
  const picks = viewing === "mine" ? mine : builtIn;

  const which = <div className="nba-which"><Segmented label="Lineup shown" options={VIEWS} value={viewing} onChange={props.onViewing} /></div>;
  const compare = mine && <p className="nba-compare"><span>{comparison}</span>{onReset && <button type="button" className="nba-link" onClick={onReset}>Reset</button>}</p>;
  const empty = !picks && <div className="nba-mine-empty">
    <strong>You haven't built a lineup yet</strong>
    <p>{solving ? "Optimizing your lineup…" : hasChanges ? "Your changes are ready. Tap Optimize to build it." : "Exclude, lock or edit a player, then tap Optimize. Built-in stays as it is."}</p>
    {!hasChanges && !solving && <button type="button" className="nba-wide" onClick={props.onChoosePlayers}>Choose players</button>}
  </div>;
  const summary = picks && <>
    <div className="nba-summary">
      <dl className="nba-totals">
        <div><dt>Projected points</dt><dd>{totalPoints(picks).toFixed(1)}</dd></div>
        <div><dt>Salary used</dt><dd>{money(totalSalary(picks))}{" "}<small><span className="nba-cap">of {money(salaryCap)} </span>· {money(salaryCap - totalSalary(picks))} left</small></dd></div>
      </dl>
      <div className="nba-actions">
        <button type="button" className="nba-wide" onClick={() => props.onCopy(picks)}>Copy</button>
        <button type="button" className="nba-wide" aria-label="Export CSV" onClick={() => props.onExport(picks)}><span className="nba-long">Export </span>CSV</button>
      </div>
    </div>
    {props.status}
  </>;
  const roster = picks && <Roster {...props} picks={picks} />;

  // Phones read straight down; wider screens put the eight short rows beside everything about them.
  if (phone) return <>{which}{compare && <div className="nba-pad">{compare}</div>}{empty}{summary}{roster}{details}</>;
  return <div className="nba-columns">
    <div>{which}{empty}{roster}</div>
    <aside aria-label="Lineup summary">{compare}{summary}{details}</aside>
  </div>;
}

function Roster({ picks, session: { builtIn, source }, viewing, top, phone, editor: { open, onOpen, actions } }: Props & { picks: LineupPick[] }) {
  const { minutes: showMinutes, ownership: showOwnership } = optionalColumns([...source.values()]);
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
                <small id={`nba-slot-${slot}`}><Positions player={player} /> {player.team} {player.excluded ? <em className="nba-tag">Excluded</em> : <TopChip id={player.id} top={top} />}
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
    {out.length > 0 && <p className="nba-out"><b>Out:</b> {out.map(({ player }, index) => {
      const short = shortName(player.name);
      return <span key={player.id}>{index > 0 && ", "}{short ? <><span aria-hidden="true">{short.initial}. {short.rest}</span><span className="sr-only">{player.name}</span></> : player.name}</span>;
    })}</p>}
  </>;
}
