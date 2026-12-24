import { useCallback, useEffect, useRef, useState } from "react";
import { NFL_LABELS, type NflSource } from "./nfl";
import { fetchNfl, type PublishedNfl } from "./nfl-loader";
import { Segmented } from "./AppHeader";
import { NflTable } from "./NflTable";
import { Dock, NewerNotice } from "./Dock";
import { newerNfl, useNewerData, type NflFiles, type NflShown } from "./newer-data";
import "./nfl.css";

const SOURCES: NflSource[] = ["main", "showdown"];
const OPTIONS = SOURCES.map((value) => ({ value, label: NFL_LABELS[value] }));

/** How old the data is, then exactly when; "ETR updated" is ETR's own time, "Fetched" is ours. */
function Freshness({ time, kind }: { time: string; kind: "etr_updated_at" | "fetched_at" }) {
  const stamp = new Intl.DateTimeFormat("en-US", { dateStyle: "medium", timeStyle: "short", timeZone: "America/New_York" }).format(new Date(time));
  const hours = Math.max(0, (Date.now() - Date.parse(time)) / 3_600_000);
  const age = hours < 1 ? `${Math.max(1, Math.floor(hours * 60))}m ago` : hours < 48 ? `${Math.floor(hours)}h ago` : `${Math.floor(hours / 24)}d ago`;
  return <p className="sheet-fresh"><span>{kind === "etr_updated_at" ? "ETR updated" : "Fetched"} {age}</span> <time dateTime={time}>{stamp} ET</time></p>;
}

/** The published files as they are now, over what an earlier check found; null when neither route answered with one. */
async function latestNfl(previous: NflFiles | null): Promise<NflFiles | null> {
  const found = await Promise.all(SOURCES.map(async (name) => {
    const result = await fetchNfl(name);
    return result.status === "loaded" ? [[name, result.file] as const] : [];
  }));
  const files = found.flat();
  return files.length ? { ...previous, ...Object.fromEntries(files) } : null;
}

/** Loads and shows both NFL sources, independent of the NBA page around it. */
export function NflView({ active = true }: { active?: boolean }) {
  const [source, setSource] = useState<NflSource>("main");
  const [results, setResults] = useState<Partial<Record<NflSource, PublishedNfl>>>({});
  const mounted = useRef(true);
  const load = useCallback((name: NflSource) => {
    setResults((current) => ({ ...current, [name]: undefined }));
    void fetchNfl(name).then((result) => { if (mounted.current) setResults((current) => ({ ...current, [name]: result })); });
  }, []);
  useEffect(() => {
    mounted.current = true;
    for (const name of SOURCES) load(name);
    return () => { mounted.current = false; };
  }, [load]);
  const result = results[source];
  const file = result?.status === "loaded" || result?.status === "example" ? result.file : null;
  const shown: NflShown = {};
  for (const name of SOURCES) {
    const held = results[name];
    if (held?.status === "loaded") shown[name] = held.file;
    else if (held?.status === "unpublished") shown[name] = null;
  }
  // Checked only while the source on screen is a published one.
  const newer = useNewerData({ shown: active && result?.status === "loaded" ? shown : null, fetchLatest: latestNfl, pick: newerNfl });
  const otherOnly = newer.offer && !newer.offer[source] ? SOURCES.find((name) => newer.offer![name]) : undefined;

  const rootRef = useRef<HTMLElement>(null);
  /** Set when the notice's buttons are about to disappear, so focus has somewhere to go. */
  const refocus = useRef(false);
  useEffect(() => {
    if (!refocus.current) return;
    refocus.current = false;
    rootRef.current?.querySelector<HTMLElement>('[aria-label="NFL slate type"] [aria-pressed="true"]')?.focus({ preventScroll: true });
  });
  const loadNewer = () => {
    const files = Object.entries(newer.offer ?? {});
    setResults((current) => ({ ...current, ...Object.fromEntries(files.map(([name, next]) => [name, { status: "loaded", file: next }])) }));
    refocus.current = true;
    document.documentElement.scrollTop = 0;
  };

  return <section ref={rootRef} className="nfl-view sheet-view" aria-label="NFL projections">
    <div className="sheet-heading">
      <div><h1>ETR projections</h1>{file && <Freshness time={file.time} kind={file.timeKind} />}</div>
      <Segmented label="NFL slate type" options={OPTIONS} value={source} onChange={setSource} />
    </div>
    {result?.status === "example" && <div className="sheet-banner" role="status">Example data. Made-up players for the local dev server, not ETR's projections.</div>}
    {!result && <p className="nfl-state" role="status">Loading {NFL_LABELS[source]} projections…</p>}
    {result?.status === "unpublished" && <p className="nfl-state" role="status">No NFL {NFL_LABELS[source]} projections have been uploaded yet.</p>}
    {result?.status === "failed" && <div className="nfl-state"><span role="alert">{result.notice}</span> <button type="button" onClick={() => load(source)}>Retry</button></div>}
    {file && <NflTable key={source} source={source} file={file} />}
    {active && <Dock>
      <NewerNotice offered={newer.offer !== null} title="Newer projections available"
        detail={otherOnly && `${NFL_LABELS[otherOnly]} only`}
        loadedText="Loaded the newer projections." dismissLabel="Dismiss newer projections notice"
        onLoad={loadNewer} onDismiss={() => { refocus.current = true; newer.dismiss(); }} />
    </Dock>}
  </section>;
}
