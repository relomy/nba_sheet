import { useEffect, useRef } from "react";
import { ChevronDown } from "lucide-react";
import type { Freshness } from "./etr-freshness";
import { FreshnessTimeline } from "./Freshness";
import { OpenOn, type Sport } from "./OpenOn";

/** What the dots, badges and bars mean; an entry shows only when its mark can. */
function ReadingKey({ sport, top, ranges, captains, leftOut }: { sport: Sport; top?: number; ranges?: boolean; captains?: boolean; leftOut?: boolean }) {
  const dot = (kind: string) => <span className={`key-dot ${kind}`} aria-hidden="true" />;
  return <>
    <h3>How to read this page</h3>
    <ul>
      <li>{dot(sport === "NBA" ? "lineup-nba" : "lineup-nfl")}<span>In the lineup you're looking at</span></li>
      <li>{dot("other")}<span>Another player</span></li>
      <li><span className="key-line" aria-hidden="true" /><span>The points a salary usually buys</span></li>
      {top !== undefined && <li><span className="nba-top" aria-hidden="true">{Math.min(3, top)}/{top}</span><span>In {Math.min(3, top)} of the top {top} lineups</span></li>}
      {ranges && <li><span className="lt-range key-range" aria-hidden="true"><i /><u /></span><span>Floor to ceiling; the mark is the projection</span></li>}
    </ul>
    {captains && <p className="key-note">Lock keeps a player in any slot. Captain makes them your captain.</p>}
    {leftOut && <p className="key-note">Players with very low projections aren't on the chart</p>}
  </>;
}

/** The slate's facts, how to read the page, and the choices that are about the whole sport. */
export function SlateDetails({ sport, fresh, asked, onAsked, facts, top, ranges, captains, leftOut, open, onToggle, children }: {
  sport: Sport;
  /** The data's times, drawn as a timeline; none for the made-up example. */
  fresh?: Freshness;
  /** The heading line asked for these details: bring them into view, then call `onAsked`. */
  asked?: boolean;
  onAsked?: () => void;
  /** Each term with its value, and advice that belongs beside it. */
  facts: [string, string, (string | null)?][];
  top?: number;
  ranges?: boolean;
  captains?: boolean;
  leftOut?: boolean;
  open: boolean;
  onToggle: (open: boolean) => void;
  children?: React.ReactNode;
}) {
  const summary = useRef<HTMLElement>(null);
  useEffect(() => {
    if (!asked) return;
    summary.current?.focus({ preventScroll: true });
    summary.current?.scrollIntoView?.({ block: "start" });
    onAsked?.();
  }, [asked]);
  return <details className="nba-details" open={open} onToggle={(event) => onToggle(event.currentTarget.open)}>
    <summary ref={summary}>Slate details<ChevronDown size={15} strokeWidth={2.6} aria-hidden="true" /></summary>
    {fresh && <FreshnessTimeline source={fresh} />}
    <dl>{facts.map(([term, value, advice]) => <div key={term}><dt>{term}</dt><dd>{value}</dd>{advice && <dd className="nba-advice">{advice}</dd>}</div>)}</dl>
    <ReadingKey sport={sport} top={top} ranges={ranges} captains={captains} leftOut={leftOut} />
    <OpenOn sport={sport} />
    {children}
  </details>;
}
