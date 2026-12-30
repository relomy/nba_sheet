import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { NFL_LABELS, nflSlates, type NflFile, type NflPlayer, type NflSource } from "./nfl";
import { CONTESTS, slotNames } from "./contests";
import { LineupLoading, SkeletonLine, useSlow } from "./LineupSkeleton";
import { failureText } from "./load-failure";
import { Notice, Say } from "./Say";
import { gameStarted, nflSlate, showdownKey, slateStart, sourceOf } from "./nfl-lineup";
import { startText } from "./nba";
import { currentSlate, losesChanges, rememberedSlate, rememberSlate, slateKeys, slateStamp } from "./nfl-slates";
import { InHeader, Segmented, ThemeFoot } from "./AppHeader";
import { NflSlatePicker } from "./NflSlatePicker";
import { NflSlateView } from "./NflSlateView";
import { hasNewer, nflFreshness } from "./etr-freshness";
import type { EtrStatus } from "./etr-status";
import { FreshnessLine } from "./Freshness";
import type { NflStamp } from "./NflSlateDetails";
import { useNow } from "./useNow";
import { openingTab, TABS, type Tab } from "./OpenOn";
import { Dock, NewerNotice } from "./Dock";
import { newerNfl, republishedNfl, sameNflRows, useNewerData, type NflShown } from "./newer-data";
import { fileOf, latestNfl, SOURCES, useNflFiles } from "./useNflFiles";
import { useWide } from "./table-parts";
import "./nba.css";
import "./nfl.css";

/** The slate's first kickoff, or that its one game has started. */
function startOf(key: string, players: NflPlayer[], now: number): string {
  if (sourceOf(key) === "showdown" && gameStarted(key.slice(showdownKey("").length), players, now)) return "Started";
  return startText(slateStart(key, players), now, { tonight: true });
}

/** Loads and shows both NFL sources, independent of the NBA page around it. */
export function NflView({ active = true, etr }: { active?: boolean; etr?: EtrStatus }) {
  const wide = useWide();
  const now = useNow(active);
  const { results, load, replace } = useNflFiles();
  const [chosen, setChosen] = useState(rememberedSlate);
  const [tab, setTab] = useState<Tab>(() => openingTab("NFL"));
  /** Every slate looked at; each stays mounted. */
  const [visited, setVisited] = useState<string[]>([]);
  /** The mounted slates with something newer data would lose. */
  const [changed, setChanged] = useState<ReadonlySet<string>>(new Set());
  /** Whether the heading line has asked for Slate details. */
  const [asked, setAsked] = useState(false);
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

  /** A file's times with its source's checks; the made-up example has none. */
  const freshOf = (stamp: NflStamp, name: NflSource, fileTime?: string) =>
    nflFreshness(stamp, results[name]?.status === "loaded" ? etr?.[name] : undefined, fileTime);
  const shown: NflShown = {};
  for (const name of SOURCES) {
    const held = results[name];
    if (held?.status === "loaded") shown[name] = held.file;
    else if (held?.status === "unpublished") shown[name] = null;
  }
  const recheck = SOURCES.some((name) => shown[name] && hasNewer(freshOf(shown[name], name)));
  // Checked only while the source on screen is a published one.
  const newer = useNewerData({
    shown: active && result?.status === "loaded" ? shown : null, fetchLatest: latestNfl, pick: newerNfl, recheck,
    // Taken on quietly: the slates keep their edits, since their rows are the same.
    onLatest: (latest, current) => { const same = republishedNfl(latest, current); if (same) replace(same); },
  });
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
    /* The tabs are in the header, outside this view, when there is one. A slate with no lineup may have neither. */
    // The other sport's view stays mounted, hidden, with controls of the same names.
    const onScreen = (place: ParentNode) => [...place.querySelectorAll<HTMLElement>(target)].find((control) => !control.closest("[hidden]"));
    (onScreen(rootRef.current!) ?? onScreen(document) ?? slateButton.current)?.focus({ preventScroll: true });
  });
  const focusTabs = () => { refocus.current = wide ? '[aria-label="Lineup shown"] [aria-pressed="true"]' : '[aria-label="NFL view"] [aria-pressed="true"]'; };

  const choose = (key: string) => {
    setChosen(key);
    rememberSlate(key);
  };
  const loadNewer = () => {
    const files = newer.take();
    if (files) replace(files);
    focusTabs();
    document.documentElement.scrollTop = 0;
  };
  /** A slate's line: its own time and checks, and what any newer file the page holds changes in it. */
  const lineFor = (file: NflFile, key: string) => {
    const name = sourceOf(key);
    const held = newer.held?.[name];
    // A newer file can drop this slate, or change only others.
    const brings = held && slateKeys(held).includes(key) && !sameNflRows(nflSlate(held, key).rows, nflSlate(file, key).rows);
    return {
      ...freshOf(slateStamp(file, key), name, file.time),
      held: brings ? { time: slateStamp(held, key).time, name: "projections", load: loadNewer } : undefined,
      coveredTo: brings ? undefined : held?.time,
      dataHeldAt: newer.heldAt,
    };
  };
  const report = useCallback((id: string, value: boolean) => setChanged((ids) => {
    if (ids.has(id) === value) return ids;
    const next = new Set(ids);
    if (value) next.add(id); else next.delete(id);
    return next;
  }), []);

  const start = file ? startOf(current, file.players, now) : "";
  const tabs = <Segmented label="NFL view" options={TABS} value={tab} onChange={setTab} />;
  const games = source === "showdown" && showdownFile ? nflSlates(showdownFile.players) : [];
  const allStarted = games.length > 0 && games.every((game) => gameStarted(game, showdownFile!.players, now));
  const hasSlate = slates.some((slate) => slate.key === current);
  /** The file is in, and none of its rows belong to the slate chosen. */
  const empty = file !== null && !hasSlate && !slateKeys(file).includes(current);
  /** Nothing to switch between while there is no slate and none is on its way. */
  const noSlate = result?.status === "unpublished" || result?.status === "failed" || empty;
  const slow = useSlow(!result);
  const example = result?.status === "example";
  const slateButton = useRef<HTMLButtonElement>(null);

  return <section ref={rootRef} className="nfl-view sheet-view" aria-label="NFL projections">
    {!noSlate && !wide && <InHeader slot="tabs" active={active}>{tabs}</InHeader>}
    <InHeader slot="line" active={active}>
      <div className="sheet-fresh">
        <NflSlatePicker value={current} results={results} now={now} onChange={choose} onRetry={() => load("showdown")} triggerRef={slateButton} />
        {/* The example's times are made up, so its tag stands where the start and age would. */}
        {start === "Started" ? <span><strong>{start}</strong></span> : start && !example && <span>{start}</span>}
        {example ? <><span className="data-tag" role="status">Example data</span><span>made-up players</span></> : file && <FreshnessLine source={lineFor(file, current)} onOpen={hasSlate ? () => setAsked(true) : undefined} />}
        {slow && <SkeletonLine width={150} />}
      </div>
    </InHeader>
    {allStarted && <Notice>No upcoming Showdown games in the latest data.</Notice>}
    <p className="sr-only" role="status">{slow ? `Loading ${NFL_LABELS[source]} projections…` : ""}</p>
    {slow && <LineupLoading slots={slotNames(CONTESTS[source === "showdown" ? "nfl-showdown" : "nfl-main"])} positions={["All", "QB", "RB", "WR", "TE", ...(source === "showdown" ? ["K"] : []), "DST"]} tab={tab} wide={wide} />}
    {noSlate && <div className="lineup-page">
      {result?.status === "unpublished"
        ? <Say title={`No ${{ main: "main", mini: "other", showdown: "Showdown" }[source]} slate yet`} body="ETR's projections haven't been uploaded. Another slate may be ready.">
          <button type="button" className="say-main" onClick={() => slateButton.current?.click()}>Choose a slate</button>
        </Say>
        : result?.status === "failed"
          ? <Say role="alert" title="Couldn't load the projections" body={failureText(result.reason)}>
            <button type="button" className="say-main" onClick={() => load(source)}>Try again</button>
          </Say>
          : <Say title={`The ${NFL_LABELS[source]} file has no players.`} />}
    </div>}
    {slates.map((slate) => {
      const held = fileOf(results[slate.source])!;
      return <NflSlateView key={slate.key} slate={slate} visible={slate.key === current} active={active} wide={wide} tab={tab} onTab={setTab}
        fresh={lineFor(held, slate.key)} asked={asked} onAsked={() => setAsked(false)} example={results[slate.source]?.status === "example"} dock={dock}
        onChanged={(value) => report(slate.key, value)} />;
    })}
    {!hasSlate && <ThemeFoot />}
    {active && <Dock>
      <NewerNotice offered={newer.offer !== null} title="Newer projections"
        detail={detail || undefined}
        loads={newer.loads} loadedText="Loaded the newer projections." dismissLabel="Dismiss newer projections notice"
        onLoad={loadNewer} onDismiss={() => { focusTabs(); newer.dismiss(); }} />
      <div ref={setDock} className="dock-slot" />
    </Dock>}
  </section>;
}
