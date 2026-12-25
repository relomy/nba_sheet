import { useEffect, useState } from "react";
import { money, type LineupPick } from "./model";
import { totalPoints, totalSalary } from "./nba";
import { Segmented } from "./AppHeader";
import type { LineupSession } from "./useLineupSession";

export type Viewing = "builtin" | "mine";
const VIEWS = [{ value: "builtin", label: "Built-in" }, { value: "mine", label: "Mine" }] as const;

/** Held back briefly, so quick work doesn't flash it. */
export function Loading({ text }: { text: string }) {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), 300);
    return () => clearTimeout(timer);
  }, []);
  return <p className="nba-loading" role="status">{slow ? text : ""}</p>;
}

export type LineupLayoutProps = {
  session: Pick<LineupSession, "builtIn" | "mine" | "comparison" | "solving" | "hasChanges">;
  viewing: Viewing;
  onViewing: (viewing: Viewing) => void;
  /** Offered beside the comparison when the change bar is not there to offer it. */
  onReset: (() => void) | null;
  salaryCap: number;
  phone: boolean;
  onCopy: (picks: LineupPick[]) => void;
  onExport: (picks: LineupPick[]) => void;
  status: React.ReactNode;
  onChoosePlayers: () => void;
  details: React.ReactNode;
  roster: (picks: LineupPick[]) => React.ReactNode;
  /** A slate menu, which shares a row with Built-in | Mine on a phone. */
  picker?: React.ReactNode;
  /** Stands in for a built-in lineup while there is none. */
  noBuiltIn?: React.ReactNode;
};

/** Built-in | Mine, the totals of the one shown, its players and what goes with them. */
export function LineupLayout(props: LineupLayoutProps) {
  const { session, viewing, phone, salaryCap, details, onReset, picker } = props;
  const { builtIn, mine, comparison, solving, hasChanges } = session;
  const picks = viewing === "mine" ? mine : builtIn.length ? builtIn : null;

  const toggle = <div className="nba-which"><Segmented label="Lineup shown" options={VIEWS} value={viewing} onChange={props.onViewing} /></div>;
  const which = picker && phone ? <div className="nfl-bar">{picker}{toggle}</div> : toggle;
  const compare = mine && <p className="nba-compare"><span>{comparison}</span>{onReset && <button type="button" className="nba-link" onClick={onReset}>Reset</button>}</p>;
  const empty = !picks && (viewing === "builtin" ? props.noBuiltIn : <div className="nba-mine-empty">
    <strong>You haven't built a lineup yet</strong>
    <p>{solving ? "Optimizing your lineup…" : hasChanges ? "Your changes are ready. Tap Optimize to build it." : "Exclude, lock or edit a player, then tap Optimize. Built-in stays as it is."}</p>
    {!hasChanges && !solving && <button type="button" className="nba-wide" onClick={props.onChoosePlayers}>Choose players</button>}
  </div>);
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
  const roster = picks && props.roster(picks);

  // Phones read straight down; wider screens put the short rows beside everything about them.
  if (phone) return <>{which}{compare && <div className="nba-pad">{compare}</div>}{empty}{summary}{roster}{details}</>;
  return <div className="nba-columns">
    <div>{which}{empty}{roster}</div>
    <aside aria-label="Lineup summary">{compare}{summary}{details}</aside>
  </div>;
}

/** Who Built-in has that Mine doesn't. */
export function OutList({ names }: { names: React.ReactNode[] }) {
  if (!names.length) return null;
  return <p className="nba-out"><b>Out:</b> {names.map((name, index) => <span key={index}>{index > 0 && ", "}{name}</span>)}</p>;
}
