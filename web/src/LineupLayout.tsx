import { useEffect, useId, useRef, useState } from "react";
import { money, type LineupPick } from "./model";
import { difference, totalPoints, totalSalary } from "./nba";
import { ThemeFoot } from "./AppHeader";
import type { CopyResult } from "./lineup-export";
import { Receipt, useFiveTaps } from "./Receipt";
import { shareCard, shortOf, type ShareCard, type ShareSport } from "./share-card";
import { ShareButton } from "./ShareButton";
import type { LineupSession } from "./useLineupSession";
import { SkeletonLineup, SkeletonTotal, useSlow } from "./LineupSkeleton";
import "./lineup.css";

export type Viewing = "builtin" | "mine";

export type LineupLayoutProps = {
  session: Pick<LineupSession, "players" | "builtIn" | "mine" | "solving" | "hasChanges">;
  viewing: Viewing;
  onViewing: (viewing: Viewing) => void;
  /** Offered on the Out line when the change bar is not there to offer it. */
  onReset: (() => void) | null;
  salaryCap: number;
  /** The slot names of this contest's lineup, in order. */
  slots: readonly string[];
  /** Resolves to whether the lineup reached the clipboard. */
  onCopy: (picks: LineupPick[]) => Promise<boolean>;
  onExport: (picks: LineupPick[]) => void;
  /** What a shared image says about this sport's players. */
  sport: ShareSport;
  /** What it says about the age of the projections on screen. */
  projections?: string;
  /** Told how sharing the image went, which then arrives as `copied`. */
  onShared: (said: CopyResult) => void;
  /** How the last copy or share went. */
  copied: CopyResult;
  /** Null where the players are already on screen. */
  onChoosePlayers: (() => void) | null;
  details: React.ReactNode;
  chart: React.ReactNode;
  roster: (picks: LineupPick[]) => React.ReactNode;
  /** Built-in is being solved, or it can't be built, and then `noBuiltIn` says why. */
  building?: boolean;
  failed?: boolean;
  noBuiltIn?: React.ReactNode;
};

const COUNTS: Record<number, string> = { 6: "Six", 8: "Eight", 9: "Nine" };

/**
 * Who the chart and the player rows mark as in the lineup. Where Mine is on screen but not yet built, no one is;
 * on the players' tab of a narrow page it isn't on screen, so Built-in stands in.
 */
export function markedIds(viewing: Viewing, mine: LineupPick[] | null, builtIn: LineupPick[], lineupOnScreen: boolean): ReadonlySet<string> {
  const picks = viewing === "builtin" ? builtIn : mine ?? (lineupOnScreen ? [] : builtIn);
  return new Set(picks.map(({ player }) => player.id));
}

/** Built-in and Mine, joined to the panel below, each carrying its total. */
function Tabs({ builtIn, mine, building, none, viewing, onViewing }: {
  builtIn: LineupPick[]; mine: LineupPick[] | null; building: boolean;
  /** What Built-in's tab says while it has no lineup. */
  none: React.ReactNode;
  viewing: Viewing; onViewing: (viewing: Viewing) => void;
}) {
  // Each mounted slate has its own tabs.
  const id = useId();
  const tab = (value: Viewing, label: string, total: React.ReactNode) =>
    <button type="button" aria-label={label} aria-describedby={id + value} aria-pressed={viewing === value} onClick={() => onViewing(value)}>
      {label}<span id={id + value} className="duo-total">{total}</span>
    </button>;
  return <div className="duo" role="group" aria-label="Lineup shown">
    {tab("builtin", "Built-in", builtIn.length > 0 ? <b>{totalPoints(builtIn).toFixed(1)}</b> : none)}
    {tab("mine", "Mine", mine
      ? <><b>{totalPoints(mine).toFixed(1)}</b>{builtIn.length > 0 && <span className="duo-delta">{difference(mine, builtIn)}</span>}</>
      : building ? <SkeletonTotal /> : <span className="duo-none">not built yet</span>)}
  </div>;
}

function Panel({ picks, card, salaryCap, onCopy, onExport, onShared, onReceipt }: { picks: LineupPick[]; card: ShareCard; onReceipt: () => void }
  & Pick<LineupLayoutProps, "salaryCap" | "onCopy" | "onExport" | "onShared">) {
  const onTaps = useFiveTaps(onReceipt);
  const [copied, setCopied] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);
  const copy = async () => {
    if (!await onCopy(picks)) return;
    setCopied(true);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setCopied(false), 1300);
  };
  return <>
    <span className="meta-salary"><b {...onTaps}>{money(totalSalary(picks))}</b><span className="sr-only"> salary used</span> · {money(salaryCap - totalSalary(picks))} left</span>
    <ShareButton card={card} onSaid={onShared} />
    {/* Both words are laid out, so the button never changes width. */}
    <button type="button" className="meta-copy" onClick={() => void copy()}>
      <span style={{ visibility: copied ? "hidden" : undefined }}>Copy</span><span style={{ visibility: copied ? undefined : "hidden" }}>Copied</span>
    </button>
    <button type="button" aria-label="Export CSV" onClick={() => onExport(picks)}>CSV</button>
  </>;
}

/** The tabs, the salary panel of the lineup shown, its players and what goes with them. */
export function LineupLayout(props: LineupLayoutProps) {
  const { session, viewing, salaryCap, details, onReset, copied } = props;
  const { builtIn, mine, solving, hasChanges } = session;
  const picks = viewing === "mine" ? mine : builtIn.length ? builtIn : null;
  const card = picks && shareCard({ sport: props.sport, session, viewing, picks, salaryCap, projections: props.projections });
  /** The receipt on screen, which keeps the lineup it was opened for. */
  const [receipt, setReceipt] = useState<ShareCard | null>(null);
  const unbuilt = viewing === "mine" && !mine;
  /** Mine is being solved for the first time, so its place shows what is coming, once the wait is worth it. */
  const building = solving && !mine;
  const buildSlow = useSlow(building);
  const builtInDue = viewing === "builtin" && !picks && Boolean(props.building);
  const slow = useSlow(Boolean(props.building) && !builtIn.length);

  return <div className={`lineup-page viewing-${viewing}`}>
    <Tabs builtIn={builtIn} mine={mine} building={buildSlow} viewing={viewing} onViewing={props.onViewing}
      none={props.failed ? <span className="duo-none">not built</span> : slow && <SkeletonTotal />} />
    {(picks || unbuilt || builtInDue) && <div className="meta">{picks && card
      ? <Panel key={viewing} picks={picks} card={card} salaryCap={salaryCap} onCopy={props.onCopy} onExport={props.onExport}
        onShared={props.onShared} onReceipt={() => setReceipt(card)} />
      : builtInDue
        ? <span className="meta-salary" role="status">{slow ? "Building the best lineup…" : ""}</span>
        : <span className="meta-salary">{buildSlow ? "Building your lineup…" : building ? "" : `${COUNTS[props.slots.length]} slots to fill`}</span>}</div>}
    {props.chart}
    {picks && <p className={copied.ok ? "sr-only" : "nba-status"} role="status">{copied.message}</p>}
    {picks ? props.roster(picks) : unbuilt && building ? <SkeletonLineup slots={props.slots} held={!buildSlow} /> : unbuilt ? <div className="lineup-empty">
      <h2>Make it yours</h2>
      <p>{hasChanges ? "Your changes are ready. Tap Optimize to build it." : "Lock, exclude or edit a player, then tap Optimize. Built-in stays as it is."}</p>
      {!hasChanges && props.onChoosePlayers && <button type="button" onClick={props.onChoosePlayers}>Choose players</button>}
    </div> : builtInDue ? slow && <SkeletonLineup slots={props.slots} /> : props.noBuiltIn}
    {picks && viewing === "mine" && <OutLine builtIn={builtIn} picks={picks} onReset={onReset} />}
    <div className="line-foot">{details}<ThemeFoot /></div>
    {receipt && <Receipt card={receipt} onClose={() => setReceipt(null)} />}
  </div>;
}

const captain = (picks: LineupPick[]) => picks.find(({ slot }) => slot === "CPT")?.player.id;

/** Who Built-in has that Mine doesn't, with the way back. */
function OutLine({ builtIn, picks, onReset }: { builtIn: LineupPick[]; picks: LineupPick[]; onReset: (() => void) | null }) {
  const ids = new Set(picks.map(({ player }) => player.id));
  const out = builtIn.filter(({ player }) => !ids.has(player.id));
  return <div className="outr">
    {onReset && <button type="button" onClick={onReset}>Reset</button>}
    <p>{out.length ? <><b>Out:</b> {out.map(({ player }, index) => {
      const short = shortOf(player);
      return <span key={player.id}>{index > 0 && ", "}{short ? <><span aria-hidden="true">{short.initial}. {short.rest}</span><span className="sr-only">{player.name}</span></> : player.name}</span>;
    })}</> : builtIn.length > 0 && `Same players as Built-in${captain(picks) === captain(builtIn) ? "" : ", different captain"}`}</p>
  </div>;
}
