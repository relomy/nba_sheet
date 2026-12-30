import React, { useCallback, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { NbaView } from "./NbaView";
import { NflView } from "./NflView";
import { AppHeader, rememberedSport, rememberSport, type Sport } from "./AppHeader";
import { hasNewer, nbaFreshness } from "./etr-freshness";
import { useEtrStatus } from "./etr-status";
import { parseSnapshot, type SlateSnapshot } from "./snapshot";
import { newerSnapshot, republishedSnapshot, useNewerData } from "./newer-data";
import { refusal } from "./load-failure";
import { fetchSnapshot, type PublishedSnapshot } from "./snapshot-loader";
import syntheticExample from "../fixtures/synthetic-example-snapshot.json";
import "@fontsource-variable/geist";
import "./style.css";

const INVALID = "That file isn't a valid snapshot.";
const OTHER_VERSION = "That file is a version this page can't read.";

/** The published snapshot as it is now, for the newer-data check; a failure or an example is no answer. */
const latestSnapshot = () => fetchSnapshot().then((result) => (result.status === "loaded" ? result.snapshot : null));

/** The page colour of each theme, for the browser's own bar. */
// Mirrors `--page` in base.css, which the browser's theme-color can't read.
const BAR_COLOUR = { dark: "#090e18", light: "#ffffff" };

function App({ openOn, firstRequest }: { openOn: Sport; firstRequest: Promise<PublishedSnapshot> | null }) {
  const [theme, setTheme] = useState<"light" | "dark">(() => {
    try {
      const saved = localStorage.getItem("baseline-theme");
      return saved === "light" || saved === "dark" ? saved : matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
    } catch { return "light"; }
  });
  /** The NBA request; null until NBA has been opened. */
  const [request, setRequest] = useState(firstRequest);
  /** How the last request ended; null while it is pending. */
  const [published, setPublished] = useState<PublishedSnapshot | null>(null);
  const [snapshot, setSnapshot] = useState<SlateSnapshot | null>(null);
  const etr = useEtrStatus();
  const [view, setView] = useState(openOn);
  const [nflOpened, setNflOpened] = useState(openOn === "nfl");
  const [error, setError] = useState("");
  const fileRef = React.useRef<HTMLInputElement>(null);
  const [imported, setImported] = useState("");
  /** The snapshot last read from a file the user picked. */
  const [fromFile, setFromFile] = useState<SlateSnapshot | null>(null);
  /** Puts a snapshot on screen, whether the user imported it or the request delivered it. */
  const showSnapshot = useCallback((next: SlateSnapshot) => {
    setSnapshot(next);
    setError("");
  }, []);

  // Nothing can be imported or edited until a request ends, so its snapshot replaces no one's work.
  useEffect(() => {
    if (!request) return;
    let ignore = false;
    void request.then((result) => {
      if (ignore) return;
      setPublished(result);
      if (result.status === "loaded" || result.status === "example") showSnapshot(result.snapshot);
    });
    return () => { ignore = true; };
  }, [request, showSnapshot]);

  /** A later time the same numbers were published under. The snapshot itself stays, and the edits made to it. */
  const [retimed, setRetimed] = useState<{ of: SlateSnapshot; updatedAt: string }>();
  const source = snapshot && (retimed?.of === snapshot ? { ...snapshot.source, updatedAt: retimed.updatedAt } : snapshot.source);

  // Only the published snapshot is checked: the user chose an import or the example.
  const newer = useNewerData({
    shown: view === "nba" && published?.status === "loaded" && published.snapshot === snapshot ? { ...snapshot, source: source! } : null,
    fetchLatest: latestSnapshot,
    pick: newerSnapshot,
    recheck: view === "nba" && source !== null && hasNewer(nbaFreshness(source, etr.nba)),
    onLatest: (latest, shown) => {
      const updatedAt = republishedSnapshot(latest, shown);
      if (updatedAt) setRetimed({ of: snapshot!, updatedAt });
    },
  });
  const loadNewer = () => {
    const next = newer.take();
    if (!next) return;
    setPublished({ status: "loaded", snapshot: next });
    showSnapshot(next);
    setImported("");
    document.documentElement.scrollTop = 0;
  };

  const retry = () => {
    newer.fetched();
    setPublished(null);
    setError("");
    setRequest(fetchSnapshot());
  };

  useEffect(() => { document.documentElement.dataset.theme = theme; document.querySelector('meta[name="theme-color"]')?.setAttribute("content", BAR_COLOUR[theme]); try { localStorage.setItem("baseline-theme", theme); } catch { /* Theme still applies for this session. */ } }, [theme]);

  useEffect(() => { document.title = `${view.toUpperCase()} lineup`; }, [view]);

  /** Says why a file was turned down; the parser's reason goes to the console. */
  const reject = (message: string, cause: unknown) => {
    console.error("SNAPSHOT_IMPORT_FAILED", cause);
    setError(snapshot ? `${message} Your lineup hasn't changed.` : message);
  };

  const loadSnapshot = (value: unknown) => {
    try {
      const next = parseSnapshot(value);
      showSnapshot(next);
      return next;
    } catch (caught) {
      reject(refusal(caught) === "unsupported" ? OTHER_VERSION : INVALID, caught);
    }
  };

  const importFile = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    // Cleared first, so importing the same slate again is announced again.
    setImported("");
    try {
      const next = loadSnapshot(JSON.parse(await file.text()));
      if (!next) return;
      setFromFile(next);
      // Import is at the bottom of the page; the new slate starts at the top.
      document.documentElement.scrollTop = 0;
      setImported(`Imported ${next.slate.name}.`);
    } catch (caught) { reject(INVALID, caught); }
  };

  const openSport = (name: Sport) => {
    setView(name);
    rememberSport(name);
    if (name === "nfl") setNflOpened(true);
    else if (!request) setRequest(fetchSnapshot());
  };

  const clearSnapshot = () => {
    setSnapshot(null);
    setError("");
    setImported("");
  };

  return <main className={`app-shell sport-${view}`}>
    <AppHeader sport={view} onSportChange={openSport}
      theme={theme} onThemeChange={() => setTheme((value) => value === "dark" ? "light" : "dark")}>
      <div className="page-wrap">
        {nflOpened && <div hidden={view !== "nfl"}><NflView active={view === "nfl"} etr={etr} /></div>}
        <div hidden={view !== "nba"}>
          {request && <NbaView snapshot={snapshot} published={published} onRetry={retry} active={view === "nba"} imported={snapshot !== null && snapshot === fromFile}
            // The checks are of the published data, not of a file the user picked.
            check={published?.status === "loaded" && published.snapshot === snapshot ? etr.nba : undefined} error={error} onDismissError={() => setError("")}
            updatedAt={source?.updatedAt} newer={{ offered: newer.offer !== null, held: newer.held?.source.updatedAt, heldAt: newer.heldAt, loads: newer.loads, onLoad: loadNewer, onDismiss: newer.dismiss }}
            onImport={() => fileRef.current?.click()}
            onClear={clearSnapshot} onShowExample={() => loadSnapshot(syntheticExample)} />}
          <input ref={fileRef} type="file" accept="application/json,.json" hidden onChange={importFile} />
        </div>
      </div>
    </AppHeader>
    <p className="sr-only" role="status">{imported}</p>
  </main>;
}

const root = createRoot(document.getElementById("root")!);
const openOn = rememberedSport();
// Opening on NFL leaves the NBA data unasked for until NBA is chosen.
root.render(<React.StrictMode><App openOn={openOn} firstRequest={openOn === "nba" ? fetchSnapshot() : null} /></React.StrictMode>);
if (import.meta.hot) import.meta.hot.dispose(() => root.unmount());
