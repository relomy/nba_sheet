import { useState } from "react";
import { Segmented } from "./AppHeader";
import { useWide } from "./table-parts";

export type Tab = "lineup" | "players";
export const TABS = [{ value: "lineup", label: "Lineup" }, { value: "players", label: "Players" }] as const;

export type Sport = "NBA" | "NFL";
const keyOf = (sport: Sport) => `${sport.toLowerCase()}-open-tab`;

/** The tab a sport opens on, Lineup unless this browser was told otherwise. */
export function openingTab(sport: Sport): Tab {
  try { return localStorage.getItem(keyOf(sport)) === "players" ? "players" : "lineup"; } catch { return "lineup"; }
}

export function OpenOn({ sport }: { sport: Sport }) {
  const [choice, setChoice] = useState(() => openingTab(sport));
  const [message, setMessage] = useState("");
  const wide = useWide();
  const choose = (next: Tab) => {
    setChoice(next);
    const label = TABS.find((tab) => tab.value === next)!.label;
    try {
      localStorage.setItem(keyOf(sport), next);
      setMessage(`Next time, ${sport} opens on ${label}.`);
    } catch {
      setMessage("This browser would not save the choice.");
    }
  };
  // A wide screen has no tabs to open on.
  if (wide) return null;
  return <>
    <div className="nba-open-on"><span>Open {sport} on</span><Segmented label={`Open ${sport} on`} options={TABS} value={choice} onChange={choose} /></div>
    <p className="nba-status" role="status">{message}</p>
  </>;
}
