import { useMemo } from "react";
import { Search } from "lucide-react";
import { formatNfl, nflPositions, ownershipAllZero, sortNfl, type NflPlayer } from "./nfl";
import { OWNERSHIP_KEYS, SORT_OPTIONS } from "./nfl-columns";
import type { NflSlate } from "./nfl-lineup";
import { editedRow } from "./nfl-view-model";
import { isEdited } from "./nba";
import { PlayerPanel, type RowEditor } from "./PlayerPanel";
import { LineupTable, Range } from "./LineupTable";
import { ListHead, NoMatch, playerCount } from "./player-list";
import { Cell, ProjectionCell, WidePlayers, type WideColumn } from "./WidePlayers";
import { nflRowParts } from "./NflRoster";
import { abovePrice, chartPlayers } from "./price-chart";
import { firstDirection, SortHeader, type Sort } from "./table-parts";
import type { LineupSession } from "./useLineupSession";

const SORT_LABELS = Object.fromEntries([...SORT_OPTIONS.main, ...SORT_OPTIONS.mini, ...SORT_OPTIONS.showdown]);

export type NflFilters = { query: string; position: string; team: string; sort: Sort };
export const NO_FILTERS: NflFilters = { query: "", position: "All", team: "All", sort: { key: "projection", direction: "desc" } };

/** One heading over the bar, sorting by either of its ends. */
function RangeHeader({ sort, onSort }: { sort: Sort; onSort: (keys: string[]) => void }) {
  const sorted = sort.key === "floor" || sort.key === "ceiling";
  const end = (key: "floor" | "ceiling", label: string, text: string) => <button type="button" aria-label={label} className={sort.key === key ? "sheet-sorted" : undefined} onClick={() => onSort([key])}>
    {text}{sort.key === key && <span aria-hidden="true">{sort.direction === "asc" ? " ↑" : " ↓"}</span>}
  </button>;
  return <th role="columnheader" scope="col" className="lt-ends" aria-sort={sorted ? (sort.direction === "asc" ? "ascending" : "descending") : "none"}>
    {end("floor", "Floor", "Floor")} to {end("ceiling", "Ceiling", "ceiling")}
  </th>;
}

type Props = {
  slate: NflSlate;
  /** Null when no lineup can be built from the slate, so there is nothing to edit. */
  session: Pick<LineupSession, "players" | "source"> | null;
  lineupIds: ReadonlySet<string>;
  lineupLabel: string;
  /** Beside the lineup, where each value has a column; otherwise the phone's list. */
  wide: boolean;
  filters: NflFilters;
  onFilters: (filters: NflFilters) => void;
  editor: RowEditor;
  searchRef: React.RefObject<HTMLInputElement | null>;
  /** The price chart, told which players the search and filters leave. */
  chart: (shown: ReadonlySet<string>) => React.ReactNode;
};

export function NflTable({ slate, session, lineupIds, lineupLabel, wide, filters, onFilters, editor: { open, onOpen, actions }, searchRef, chart }: Props) {
  const { source, rows: published } = slate;
  const { query, sort: chosen } = filters;
  const positions = useMemo(() => nflPositions(published), [published]);
  const position = positions.includes(filters.position) ? filters.position : "All";
  const teams = useMemo(() => [...new Set(published.map((row) => String(row.team ?? "")).filter(Boolean))].sort(), [published]);
  const team = teams.includes(filters.team) ? filters.team : "All";

  // Ownership is judged on the whole slate, never on the filtered rows.
  const showOwnership = source !== "showdown" || !ownershipAllZero(published);
  // Main's file alone has a floor, so only its table draws the range.
  const showRange = source === "main";
  const sortable = wide
    ? ["position", "player", "salary", "points_per_1k", ...(source === "main" ? ["small_own", "large_own", "floor"] : source === "mini" ? ["own"] : ["total_own", "cpt_own"]), "ceiling", "projection"]
    : SORT_OPTIONS[source].map(([key]) => key);
  const offered = (key: string) => (showOwnership || !OWNERSHIP_KEYS.has(key)) && sortable.includes(key);
  const sort: Sort = offered(chosen.key) ? chosen : NO_FILTERS.sort;

  const current = new Map(session?.players.map((player) => [player.id, player]));
  const players = slate.players.map((original) => current.get(original.id) ?? original);
  const above = abovePrice(chartPlayers(players, session?.source ?? new Map(slate.players.map((player) => [player.id, player]))), lineupIds, slate.contest === "nfl-main");
  const entries = slate.players.map((original, index) => {
    const player = players[index];
    const row: NflPlayer = { ...editedRow(published[index], player, original), above: above.get(original.id) ?? null };
    return { id: original.id, player, original, row };
  });
  // Rows keep their order while values are edited; only a new sort, new data or a return to the tab reorders them.
  const order = useMemo(() => {
    const ids = new Map(entries.map((entry) => [entry.row, entry.id]));
    return sortNfl(entries.map((entry) => entry.row), sort.key, sort.direction).map((row) => ids.get(row)!);
  }, [sort.key, sort.direction, slate]);
  const byId = new Map(entries.map((entry) => [entry.id, entry]));
  const needle = query.trim().toLowerCase();
  const rows = order.map((id) => byId.get(id)!).filter(({ row }) => (position === "All" || row.position === position) && (team === "All" || row.team === team) && String(row.player).toLowerCase().includes(needle));

  /** A header flips the order of whichever of its values is sorted, else sorts by its top one. */
  const onSort = (keys: string[]) => onFilters({ ...filters, sort: keys.includes(sort.key)
    ? { key: sort.key, direction: sort.direction === "asc" ? "desc" : "asc" }
    : { key: keys[0], direction: firstDirection(keys[0]) } });

  const header = (keys: string[], label: string, sub?: string, short?: string) =>
    <SortHeader labels={SORT_LABELS} key={keys[0]} keys={keys.filter(offered)} label={label} short={short} sub={sub} sort={sort} onSort={onSort} />;
  const showdown = source === "showdown";
  const inList = () => {
    const parts = nflRowParts(slate);
    const under = sort.key === "floor" ? "floor" : "ceiling";
    return rows.map(({ id, player, original, row }) => ({
      ...parts.row(row), slot: String(row.position ?? ""), player, held: player, isNew: false, edited: isEdited(player, original),
      value: formatNfl(row.points_per_1k, "value"), under: formatNfl(row[under], "number"),
      inLineup: lineupIds.has(id) ? lineupLabel : undefined,
      panel: session ? <PlayerPanel player={player} source={original} actions={actions} unedited="from ETR" showdown={showdown} /> : undefined,
    }));
  };
  const list = () => {
    const ownHead = nflRowParts(slate).ownHead;
    return <LineupTable list label="Players" className={showdown ? "nfl-roster" : "nfl-roster nfl-roster-main"} own={ownHead} open={open} onOpen={onOpen}
      head={<ListHead count={rows.length}>
        {header(showdown ? ["salary", "points_per_1k", "cpt_salary"] : ["salary", "points_per_1k"], "Salary", "/$1K")}
        {ownHead !== null && header(showdown ? ["total_own", "cpt_own"] : source === "mini" ? ["own"] : ["small_own", "large_own"], "Own", ownHead || undefined)}
        {header(showdown ? ["projection", "ceiling", "cpt_projection"] : ["projection", "ceiling", "floor"], "Proj", sort.key === "floor" ? "floor" : "ceiling")}
      </ListHead>}
      rows={inList()} />;
  };
  const table = () => {
    const owners: [key: string, label: string, short: string][] = !showOwnership ? []
      : source === "main" ? [["small_own", "Small own", "Own"], ["large_own", "Large own", "Large own"]]
      : source === "mini" ? [["own", "Own", "Own"]]
      : [["total_own", "Total own", "Own"], ["cpt_own", "Captain own", "CPT own"]];
    const columns: WideColumn[] = [
      { track: "var(--w-salary)", head: header(["salary"], "Salary") },
      { track: "var(--w-value)", head: header(["points_per_1k"], "Points per $1K", undefined, "Pts/$1K") },
      ...owners.map(([key, label, short], index) => ({ track: index ? "var(--w-own2)" : "var(--w-own)", head: header([key], label, undefined, short) })),
      showRange
        ? { track: "var(--w-range)", head: <RangeHeader key="range" sort={sort} onSort={onSort} /> }
        : { track: "var(--w-top)", head: header(["ceiling"], "Ceiling") },
      { track: "var(--w-proj)", head: header(["projection"], "Projection", undefined, "Proj") },
    ];
    const listed = inList();
    // A Showdown has one game, so its rows name the team alone.
    return <WidePlayers open={open} onOpen={onOpen} columns={columns}
      position={header(["position"], "Position", undefined, "Pos")}
      name={header(["player"], "Player", undefined, playerCount(rows.length))}
      rows={rows.map(({ player, row }, index) => ({
        ...listed[index], ...(showdown ? { sub: <span>{row.team}</span> } : {}),
        cells: <>
          <Cell>{formatNfl(row.salary, "money")}</Cell>
          <Cell>{listed[index].value}</Cell>
          {owners.map(([key]) => <Cell key={key}>{formatNfl(row[key], "percent")}</Cell>)}
          <Cell>{showRange ? listed[index].range && <span className="lt-bar"><Range range={listed[index].range} projection={player.projection} /></span> : formatNfl(row.ceiling, "number")}</Cell>
          <ProjectionCell player={player} edited={listed[index].edited} />
        </>,
        range: undefined,
      }))} />;
  };

  return <div className={`nfl-body nfl-${source === "mini" ? "main" : source}${showOwnership ? "" : " nfl-no-own"}`}>
    {wide && chart(new Set(rows.map(({ id }) => id)))}
    <div className="sheet-controls nba-controls">
      <div className="sheet-filters">
        <label className="sheet-search"><Search size={16} aria-hidden="true" /><input ref={searchRef} type="search" aria-label="Search NFL players" placeholder="Search" autoComplete="off" aria-keyshortcuts="/" value={query} onChange={(event) => onFilters({ ...filters, query: event.target.value })} /></label>
        <select className="sheet-select nba-team" aria-label="Team" value={team} onChange={(event) => onFilters({ ...filters, team: event.target.value })}>
          <option value="All">Team</option>{teams.map((name) => <option key={name}>{name}</option>)}
        </select>
      </div>
      {!wide && <select className="sheet-select nba-sort" aria-label="Sort" value={sort.key} onChange={(event) => onFilters({ ...filters, sort: { key: event.target.value, direction: firstDirection(event.target.value) } })}>{SORT_OPTIONS[source].filter(([key]) => offered(key)).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select>}
      <div className="sheet-chips" role="group" aria-label="Position">{["All", ...positions].map((name) => <button key={name} type="button" aria-pressed={position === name} onClick={() => onFilters({ ...filters, position: name })}><span>{name}</span></button>)}</div>
    </div>
    {!wide && chart(new Set(rows.map(({ id }) => id)))}
    {!showOwnership && <p className="sheet-note">Ownership hidden: all players are at 0%.</p>}
    <p className="sr-only" role="status">{rows.length} {rows.length === 1 ? "player" : "players"} shown</p>
    {rows.length === 0
      ? <NoMatch advice="Try another position or team." onClear={() => onFilters({ ...NO_FILTERS, sort: filters.sort })} />
      : wide ? table() : list()}
  </div>;
}
