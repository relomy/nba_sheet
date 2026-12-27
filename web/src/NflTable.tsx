import { Fragment, useMemo } from "react";
import { Search } from "lucide-react";
import { formatNfl, NFL_COLUMNS, nflPositions, ownershipAllZero, sortNfl, type NflPlayer } from "./nfl";
import { OWNERSHIP_KEYS, SORT_OPTIONS } from "./nfl-columns";
import type { NflSlate } from "./nfl-lineup";
import { editedRow } from "./nfl-view-model";
import { isEdited } from "./nba";
import { InMark, StateMark } from "./NbaPlayer";
import { PlayerPanel, type RowEditor } from "./PlayerPanel";
import { LineupTable } from "./LineupTable";
import { ListHead, NoMatch } from "./player-list";
import { nflRowParts } from "./NflRoster";
import { kickoffStyle, opponentCell } from "./NflCell";
import { abovePrice, chartPlayers } from "./price-chart";
import { firstDirection, PlayerName, SortHeader, type Sort } from "./table-parts";
import type { LineupSession } from "./useLineupSession";

const SORT_LABELS = Object.fromEntries([...SORT_OPTIONS.main, ...SORT_OPTIONS.mini, ...SORT_OPTIONS.showdown]);

export type NflFilters = { query: string; position: string; team: string; sort: Sort };
export const NO_FILTERS: NflFilters = { query: "", position: "All", team: "All", sort: { key: "projection", direction: "desc" } };

const Position = ({ player }: { player: NflPlayer }) => <span className="sheet-pos" data-pos={player.position}>{player.position}</span>;

type Props = {
  slate: NflSlate;
  /** Null when no lineup can be built from the slate, so there is nothing to edit. */
  session: Pick<LineupSession, "players" | "source"> | null;
  lineupIds: ReadonlySet<string>;
  lineupLabel: string;
  phone: boolean;
  filters: NflFilters;
  onFilters: (filters: NflFilters) => void;
  editor: RowEditor;
  searchRef: React.RefObject<HTMLInputElement | null>;
  /** The price chart, told which players the search and filters leave. */
  chart: (shown: ReadonlySet<string>) => React.ReactNode;
};

export function NflTable({ slate, session, lineupIds, lineupLabel, phone, filters, onFilters, editor: { open, onOpen, actions }, searchRef, chart }: Props) {
  const { source, rows: published } = slate;
  const { query, sort: chosen } = filters;
  const positions = useMemo(() => nflPositions(published), [published]);
  const position = positions.includes(filters.position) ? filters.position : "All";
  const teams = useMemo(() => [...new Set(published.map((row) => String(row.team ?? "")).filter(Boolean))].sort(), [published]);
  const team = teams.includes(filters.team) ? filters.team : "All";

  // Ownership is judged on the whole slate, never on the filtered rows.
  const showOwnership = source !== "showdown" || !ownershipAllZero(published);
  const offered = (key: string) => (showOwnership || !OWNERSHIP_KEYS.has(key)) && (phone || key !== "above");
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

  const columns = NFL_COLUMNS[source].filter((column) => offered(column.key));
  const kickoff = kickoffStyle(published, false, source === "showdown");
  const header = (keys: string[], label: string, sub?: string) =>
    <SortHeader labels={SORT_LABELS} keys={keys.filter(offered)} label={label} sub={sub} sort={sort} onSort={onSort} />;
  const list = () => {
    const parts = nflRowParts(slate);
    const under = sort.key === "floor" ? "floor" : "ceiling";
    const showdown = source === "showdown";
    return <LineupTable list label="Players" className={showdown ? "nfl-roster" : "nfl-roster nfl-roster-main"} own={parts.ownHead} open={open} onOpen={onOpen}
      head={<ListHead count={rows.length}>
        {header(showdown ? ["salary", "points_per_1k", "cpt_salary"] : ["salary", "points_per_1k"], "Salary", "/$1K")}
        {parts.ownHead !== null && header(showdown ? ["total_own", "cpt_own"] : source === "mini" ? ["own"] : ["small_own", "large_own"], "Own", parts.ownHead || undefined)}
        {header(showdown ? ["projection", "ceiling", "cpt_projection"] : ["projection", "ceiling", "floor"], "Proj", under)}
      </ListHead>}
      rows={rows.map(({ id, player, original, row }) => {
        const value = row.points_per_1k;
        return {
          ...parts.row(row), slot: String(row.position ?? ""), player, held: player, isNew: false, edited: isEdited(player, original),
          value: formatNfl(value, "value"), under: formatNfl(row[under], "number"),
          inLineup: lineupIds.has(id) ? lineupLabel : undefined,
          panel: session ? <PlayerPanel player={player} source={original} actions={actions} unedited="from ETR" showdown={showdown} /> : undefined,
        };
      })} />;
  };

  return <div className={`nfl-body nfl-${source === "mini" ? "main" : source}${showOwnership ? "" : " nfl-no-own"}`}>
    <div className="sheet-controls nba-controls">
      <label className="sheet-search"><Search size={16} aria-hidden="true" /><input ref={searchRef} type="search" aria-label="Search NFL players" placeholder="Search" autoComplete="off" aria-keyshortcuts="/" value={query} onChange={(event) => onFilters({ ...filters, query: event.target.value })} /></label>
      <select className="sheet-select nba-team" aria-label="Team" value={team} onChange={(event) => onFilters({ ...filters, team: event.target.value })}>
        <option value="All">Team</option>{teams.map((name) => <option key={name}>{name}</option>)}
      </select>
      {phone && <select className="sheet-select nba-sort" aria-label="Sort" value={sort.key} onChange={(event) => onFilters({ ...filters, sort: { key: event.target.value, direction: firstDirection(event.target.value) } })}>{SORT_OPTIONS[source].filter(([key]) => offered(key)).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select>}
      <div className="sheet-chips" role="group" aria-label="Position">{["All", ...positions].map((name) => <button key={name} type="button" aria-pressed={position === name} onClick={() => onFilters({ ...filters, position: name })}><span>{name}</span></button>)}</div>
    </div>
    {chart(new Set(rows.map(({ id }) => id)))}
    {!phone && session && <div className="nba-legend">
      <span className="nba-key">{lineupIds.size > 0 && <><InMark />{lineupLabel}</>}</span>
      <span>Select a player to edit</span>
    </div>}
    {!showOwnership && <p className="sheet-note">Ownership hidden: all players are at 0%.</p>}
    <p className="sr-only" role="status">{rows.length} {rows.length === 1 ? "player" : "players"} shown</p>
    {rows.length === 0
      ? <NoMatch advice="Try another position or team." onClear={() => onFilters({ ...NO_FILTERS, sort: filters.sort })} />
      : phone ? list()
      : <div className="sheet-scroll"><table className="sheet-table nba-table" aria-label="Players">
        <thead><tr>{columns.map((column) => <SortHeader labels={SORT_LABELS} key={column.key} className={column.key === "player" ? "sheet-who" : column.format === "text" ? "sheet-text" : undefined} keys={[column.key]} label={column.label} sort={sort} onSort={onSort} />)}</tr></thead>
        <tbody>{rows.map(({ id, player, original, row }) => {
          const isOpen = open === id;
          const inLineup = lineupIds.has(id);
          const edited = isEdited(player, original) ? "nba-edited" : undefined;
          const mark = <StateMark player={player} />;
          const name = <span className="nba-name">{mark}<PlayerName name={String(row.player)} shorten={row.position !== "DST"} />{inLineup && <><InMark /><span className="sr-only">{lineupLabel}</span></>}</span>;
          return <Fragment key={id}>
            <tr data-player={id} className={`${session ? "nba-row" : ""} ${player.excluded ? "nba-excluded" : ""} ${isOpen ? "nba-open" : ""}`} onClick={session ? () => onOpen(isOpen ? null : id) : undefined}>
              <td className="sheet-who">{session
                ? <button type="button" className="nba-name-button" aria-expanded={isOpen} aria-label={`Edit ${String(row.player)}`}
                  aria-description={[player.captain ? "Captain" : player.locked && "Locked", player.excluded && "Excluded", inLineup && lineupLabel].filter(Boolean).join(", ") || undefined}>{name}</button>
                : name}</td>
              {columns.slice(1).map((column) => {
                if (column.key === "position") return <td key={column.key} className="sheet-text"><Position player={row} /></td>;
                const text = column.key === "opponent" ? opponentCell(row, kickoff) : formatNfl(row[column.key], column.format);
                const classes = [sort.key === column.key && "sheet-sorted", column.key === "projection" && edited].filter(Boolean).join(" ");
                return <td key={column.key} className={column.format === "text" ? "sheet-text" : undefined}><span className={classes || undefined}>{text}</span></td>;
              })}
            </tr>
            {isOpen && session && <tr className="nba-panel-row"><td colSpan={columns.length}>
              <PlayerPanel player={player} source={original} actions={actions} unedited="from ETR" showdown={source === "showdown"} /></td></tr>}
          </Fragment>;
        })}</tbody>
      </table></div>}
  </div>;
}
