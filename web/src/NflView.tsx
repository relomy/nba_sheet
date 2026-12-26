import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { NFL_LABELS, nflSlates } from "./nfl";
import { gameStarted, nflSlate, sourceOf } from "./nfl-lineup";
import { currentSlate, losesChanges, rememberedSlate, rememberSlate, slateKeys, slateStamp } from "./nfl-slates";
import { Segmented } from "./AppHeader";
import { NflSlatePicker } from "./NflSlatePicker";
import { NflSlateView } from "./NflSlateView";
import { stampText, type NflStamp } from "./NflSlateDetails";
import { openingTab, TABS, type Tab } from "./OpenOn";
import { Dock, NewerNotice } from "./Dock";
import { newerNfl, useNewerData, type NflShown } from "./newer-data";
import { fileOf, latestNfl, SOURCES, useNflFiles } from "./useNflFiles";
import { usePhone } from "./table-parts";
import "./nba.css";
import "./nfl.css";

/** How old the data is, then exactly when; "ETR updated" is ETR's own time, "Fetched" is ours. */
function Freshness({ time, timeKind }: NflStamp) {
  const hours = Math.max(0, (Date.now() - Date.parse(time)) / 3_600_000);
  const age = hours < 1 ? `${Math.max(1, Math.floor(hours * 60))}m ago` : hours < 48 ? `${Math.floor(hours)}h ago` : `${Math.floor(hours / 24)}d ago`;
  return <p className="sheet-fresh"><span>{timeKind === "etr_updated_at" ? "ETR updated" : "Fetched"} {age}</span> <time dateTime={time}>{stampText(time)}</time></p>;
}

/** The time, read again every 20 seconds while the view is on screen so a kickoff shows within about a minute. */
function useNow(active: boolean): number {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (!active) return;
    setNow(Date.now());
    const timer = setInterval(() => setNow(Date.now()), 20_000);
    return () => clearInterval(timer);
  }, [active]);
  return now;
}

/** Loads and shows both NFL sources, independent of the NBA page around it. */
export function NflView({ active = true }: { active?: boolean }) {
  const phone = usePhone();
  const now = useNow(active);
  const { results, load, replace } = useNflFiles();
  const [chosen, setChosen] = useState(rememberedSlate);
  const [tab, setTab] = useState<Tab>(() => openingTab("NFL"));
  /** Every slate looked at; each stays mounted. */
  const [visited, setVisited] = useState<string[]>([]);
  /** The mounted slates with something newer data would lose. */
  const [changed, setChanged] = useState<ReadonlySet<string>>(new Set());
  const [dock, setDock] = useState<HTMLDivElement | null>(null);

  const current = currentSlate(chosen, results, now, visited);
  const source = sourceOf(current);
  const result = results[source];
  const file = fileOf(result);
  if (file && !visited.includes(current) && slateKeys(file).includes(current)) setVisited([...visited, current]);
  const mainFile = fileOf(results.main);
  const miniFile = fileOf(results.mini);
  const showdownFile = fileOf(results.showdown);
  const slates = useMemo(() => visited.flatMap((key) => {
    const held = { main: mainFile, mini: miniFile, showdown: showdownFile }[sourceOf(key)];
    return held && slateKeys(held).includes(key) ? [nflSlate(held, key)] : [];
  }), [visited, mainFile, miniFile, showdownFile]);

  const shown: NflShown = {};
  for (const name of SOURCES) {
    const held = results[name];
    if (held?.status === "loaded") shown[name] = held.file;
    else if (held?.status === "unpublished") shown[name] = null;
  }
  // Checked only while the source on screen is a published one.
  const newer = useNewerData({ shown: active && result?.status === "loaded" ? shown : null, fetchLatest: latestNfl, pick: newerNfl });
  const otherOnly = newer.offer && !newer.offer[source] ? SOURCES.find((name) => newer.offer![name]) : undefined;
  const detail = [
    otherOnly && `${NFL_LABELS[otherOnly]} only`,
    newer.offer && losesChanges(newer.offer, results, changed) && "Your changes won't carry over",
  ].filter(Boolean).join(". ");

  const rootRef = useRef<HTMLElement>(null);
  /** The control about to be replaced or removed, so focus has somewhere to go. */
  const refocus = useRef<string | null>(null);
  useEffect(() => {
    const target = refocus.current;
    if (!target) return;
    refocus.current = null;
    rootRef.current?.querySelector<HTMLElement>(target)?.focus({ preventScroll: true });
  });
  const focusTabs = () => { refocus.current = '[aria-label="NFL view"] [aria-pressed="true"]'; };

  const choose = (key: string) => {
    setChosen(key);
    rememberSlate(key);
    // Each slate draws the menu for itself.
    refocus.current = '[aria-label="Slate"]';
  };
  const loadNewer = () => {
    if (newer.offer) replace(newer.offer);
    focusTabs();
    document.documentElement.scrollTop = 0;
  };
  const report = useCallback((id: string, value: boolean) => setChanged((ids) => {
    if (ids.has(id) === value) return ids;
    const next = new Set(ids);
    if (value) next.add(id); else next.delete(id);
    return next;
  }), []);

  const picker = <NflSlatePicker value={current} mini={results.mini} showdown={results.showdown} now={now} onChange={choose} />;
  const tabs = <Segmented label="NFL view" options={TABS} value={tab} onChange={setTab} />;
  const games = source === "showdown" && showdownFile ? nflSlates(showdownFile.players) : [];
  const allStarted = games.length > 0 && games.every((game) => gameStarted(game, showdownFile!.players, now));
  const hasSlate = slates.some((slate) => slate.key === current);

  return <section ref={rootRef} className="nfl-view sheet-view" aria-label="NFL projections">
    <div className="sheet-heading">
      <div><h1>ETR projections</h1>{file && <Freshness {...slateStamp(file, current)} />}</div>
      {phone ? tabs : <div className="nfl-tools">{picker}{tabs}</div>}
    </div>
    {result?.status === "example" && <div className="sheet-banner" role="status">Example data. Made-up players for the local dev server, not ETR's projections.</div>}
    {!hasSlate && phone && <div className="nfl-bar alone">{picker}</div>}
    {allStarted && <p className="nfl-state nfl-all-started" role="status">No upcoming Showdown games in the latest data</p>}
    {!result && <p className="nfl-state" role="status">Loading {NFL_LABELS[source]} projections…</p>}
    {result?.status === "unpublished" && <p className="nfl-state" role="status">No NFL {NFL_LABELS[source]} projections have been uploaded yet.</p>}
    {result?.status === "failed" && <div className="nfl-state"><span role="alert">{result.notice}</span> <button type="button" onClick={() => load(source)}>Retry</button></div>}
    {file && !hasSlate && !slateKeys(file).includes(current) && <p className="nfl-state" role="status">The {NFL_LABELS[source]} file has no players.</p>}
    {slates.map((slate) => {
      const held = fileOf(results[slate.source])!;
      return <NflSlateView key={slate.key} slate={slate} visible={slate.key === current} active={active} phone={phone} tab={tab} onTab={setTab}
        picker={picker} stamp={slateStamp(held, slate.key)} example={results[slate.source]?.status === "example"} dock={dock}
        onChanged={(value) => report(slate.key, value)} />;
    })}
    {active && <Dock>
      <NewerNotice offered={newer.offer !== null} title="Newer projections available"
        detail={detail || undefined}
        loadedText="Loaded the newer projections." dismissLabel="Dismiss newer projections notice"
        onLoad={loadNewer} onDismiss={() => { focusTabs(); newer.dismiss(); }} />
      <div ref={setDock} className="dock-slot" />
    </Dock>}
  </section>;
}
