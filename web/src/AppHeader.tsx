import { createContext, useContext, useState } from "react";
import { createPortal } from "react-dom";
import "./page-header.css";

/** A set of exclusive choices drawn as one track, the selected one raised. */
export function Segmented<T extends string>({ label, options, value, onChange }: {
  label: string; options: readonly { value: T; label: string }[]; value: T; onChange: (value: T) => void;
}) {
  return <div className="seg" role="group" aria-label={label}>{options.map((option) => (
    <button key={option.value} type="button" aria-pressed={value === option.value} onClick={() => onChange(option.value)}><span>{option.label}</span></button>
  ))}</div>;
}

export type Sport = "nba" | "nfl";
const SPORTS: [Sport, string][] = [["nba", "NBA"], ["nfl", "NFL"]];

const STORE = "open-sport";

/** The sport last chosen, NBA until one has been. */
export function rememberedSport(): Sport {
  try { return localStorage.getItem(STORE) === "nfl" ? "nfl" : "nba"; } catch { return "nba"; }
}

export function rememberSport(sport: Sport) {
  try { localStorage.setItem(STORE, sport); } catch { /* The choice still holds for this visit. */ }
}

/** The parts of the header that belong to the sport on screen. */
type Slot = "tabs" | "line";
type Header = { theme: "light" | "dark"; onThemeChange: () => void; slots: Partial<Record<Slot, HTMLElement>> };
const HeaderContext = createContext<Header | null>(null);

/** Puts the on-screen view's children in the header; a view rendered on its own, as in tests, keeps them where they are. */
export function InHeader({ slot, active, children }: { slot: Slot; active: boolean; children: React.ReactNode }) {
  const header = useContext(HeaderContext);
  if (!header) return <>{children}</>;
  const target = header.slots[slot];
  return active && target ? createPortal(children, target) : null;
}

/** The theme switch at the bottom of a narrow page; wide ones have it in the header. */
export function ThemeFoot() {
  const header = useContext(HeaderContext);
  if (!header) return null;
  return <div className="theme-foot"><button type="button" onClick={header.onThemeChange}>{header.theme === "dark" ? "Light" : "Dark"} mode</button></div>;
}

/** The heading that switches sport, with a place for that sport's tabs and slate line. */
export function AppHeader({ sport, onSportChange, theme, onThemeChange, children }: {
  sport: Sport; onSportChange: (sport: Sport) => void; theme: "light" | "dark"; onThemeChange: () => void; children: React.ReactNode;
}) {
  const [tabs, setTabs] = useState<HTMLDivElement | null>(null);
  const [line, setLine] = useState<HTMLDivElement | null>(null);
  return <HeaderContext.Provider value={{ theme, onThemeChange, slots: { tabs: tabs ?? undefined, line: line ?? undefined } }}>
    <header className="page-head">
      <h1>{SPORTS.map(([value, label]) => <button key={value} type="button" aria-pressed={sport === value} onClick={() => onSportChange(value)}>{label}</button>)}</h1>
      <div className="page-tabs" ref={setTabs} />
      <div className="page-line" ref={setLine} />
      <button className="page-theme" type="button" onClick={onThemeChange} aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}>
        <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><circle cx="12" cy="12" r="8.5" /><path d="M12 3.5v17a8.5 8.5 0 0 0 0-17z" fill="currentColor" /></svg>
      </button>
    </header>
    {children}
  </HeaderContext.Provider>;
}
