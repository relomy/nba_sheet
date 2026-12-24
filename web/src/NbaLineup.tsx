import { Fragment } from "react";
import { ChevronDown } from "lucide-react";
import { money, type LineupPick, type Player } from "./model";
import { totalPoints, totalSalary } from "./nba";
import { Ownership, PlayerPanel, Positions, Salary, StateMark, TopChip, TopKey, ValueText, type PlayerActions } from "./NbaPlayer";
import type { TopLineups } from "./snapshot";
import { Segmented } from "./AppHeader";
import { PlayerName, shortName } from "./table-parts";

export type Viewing = "builtin" | "mine";
const VIEWS = [{ value: "builtin", label: "Built-in" }, { value: "mine", label: "Mine" }] as const;

type Props = {
  builtIn: LineupPick[];
  /** The user's solved lineup, if there is one. */
  mine: LineupPick[] | null;
  viewing: Viewing;
  onViewing: (viewing: Viewing) => void;
  comparison: string;
  /** Offered beside the comparison when the change bar is not there to offer it. */
  onReset: (() => void) | null;
  source: ReadonlyMap<string, Player>;
  players: Player[];
  salaryCap: number;
  top?: TopLineups;
  phone: boolean;
  open: string | null;
  onOpen: (id: string | null) => void;
  actions: PlayerActions;
  onCopy: (picks: LineupPick[]) => void;
  onExport: (picks: LineupPick[]) => void;
  status: React.ReactNode;
  solving: boolean;
  hasChanges: boolean;
  onChoosePlayers: () => void;
  details: React.ReactNode;
};

export function NbaLineup(props: Props) {
  const { builtIn, mine, viewing, phone, salaryCap, details, comparison, onReset } = props;
  const picks = viewing === "mine" ? mine : builtIn;

  const which = <div className="nba-which"><Segmented label="Lineup shown" options={VIEWS} value={viewing} onChange={props.onViewing} /></div>;
  const compare = mine && <p className="nba-compare"><span>{comparison}</span>{onReset && <button type="button" className="nba-link" onClick={onReset}>Reset</button>}</p>;
  const empty = !picks && <div className="nba-mine-empty">
    <strong>You haven't built a lineup yet</strong>
    <p>{props.solving ? "Optimizing your lineup…" : props.hasChanges ? "Your changes are ready. Tap Optimize to build it." : "Exclude, lock or edit a player, then tap Optimize. Built-in stays as it is."}</p>
    {!props.hasChanges && !props.solving && <button type="button" className="nba-wide" onClick={props.onChoosePlayers}>Choose players</button>}
  </div>;
  const summary = picks && <>
    <dl className="nba-totals">
      <div><dt>Projected points</dt><dd>{totalPoints(picks).toFixed(1)}</dd></div>
      <div><dt>Salary used</dt><dd>{money(totalSalary(picks))}<small>of {money(salaryCap)} · {money(salaryCap - totalSalary(picks))} left</small></dd></div>
    </dl>
    <div className="nba-actions">
      <button type="button" className="nba-wide" onClick={() => props.onCopy(picks)}>Copy</button>
      <button type="button" className="nba-wide" onClick={() => props.onExport(picks)}>Export CSV</button>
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

function Roster({ picks, builtIn, viewing, source, players, top, phone, open, onOpen, actions }: Props & { picks: LineupPick[] }) {
  const showMinutes = players.some((player) => player.minutes !== 0);
  const showOwnership = players.some((player) => player.ownership !== undefined);
  const builtInIds = new Set(builtIn.map(({ player }) => player.id));
  const ids = new Set(picks.map(({ player }) => player.id));
  const out = viewing === "mine" ? builtIn.filter(({ player }) => !ids.has(player.id)) : [];
  return <>
    <div className="nba-legend nba-keyrow">{top && <TopKey top={top} />}<span>{phone ? "Tap" : "Select"} a player to edit</span></div>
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
        const edited = player.projection !== original.projection;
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
    {out.length > 0 && <p className="nba-out"><b>Out:</b> {out.map(({ player }, index) => {
      const short = shortName(player.name);
      return <span key={player.id}>{index > 0 && ", "}{short ? <><span aria-hidden="true">{short.initial}. {short.rest}</span><span className="sr-only">{player.name}</span></> : player.name}</span>;
    })}</p>}
  </>;
}
