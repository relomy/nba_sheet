import { Check, Clock, Moon } from "lucide-react";
import { readFreshness, type CheckState, type Freshness } from "./etr-freshness";
import { useNow } from "./useNow";
import "./freshness.css";

const ICONS: Record<CheckState, typeof Check | null> = { unknown: null, ok: Check, checked: null, newer: null, closed: Moon, failing: Clock, overdue: Clock };

/** The heading line's age and last check; tapping it opens the timeline in Slate details. */
export function FreshnessLine({ source, onOpen }: { source: Freshness; onOpen?: () => void }) {
  const { state, age, detail } = readFreshness(source, useNow());
  const Icon = ICONS[state];
  const content = <>
    {Icon && <Icon size={14} strokeWidth={2.4} aria-hidden="true" />}
    <span><strong>{age}</strong>{detail && ` · ${detail}`}</span>
  </>;
  return onOpen
    ? <button type="button" className="fresh-line" data-state={state} aria-description="Opens Slate details" onClick={onOpen}>{content}</button>
    : <span className="fresh-line" data-state={state}>{content}</span>;
}

/** When the data was updated, when it was last checked and when the next check is due. */
export function FreshnessTimeline({ source }: { source: Freshness }) {
  const { rows } = readFreshness(source, useNow());
  return <ol className="fresh-rows">{rows.map(({ mark, title, note, value }) => <li key={title} data-mark={mark}>
    <div>{title}{note && <small>{note}</small>}</div><span>{value}</span>
  </li>)}</ol>;
}
