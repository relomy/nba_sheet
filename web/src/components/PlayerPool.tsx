import React, { useMemo, useState } from "react";
import {
  columnFilteringFeature,
  createFilteredRowModel,
  createSortedRowModel,
  flexRender,
  globalFilteringFeature,
  rowSortingFeature,
  sortFn_basic,
  sortFn_text,
  tableFeatures,
  useTable,
  type ColumnDef,
  type SortingState,
} from "@tanstack/react-table";
import { ArrowDownUp, Ban, Check, ChevronDown, Filter, LockKeyhole, Search } from "lucide-react";
import type { Player } from "../model";
import type { TopLineups } from "../snapshot";
import { money } from "../model";

const features = tableFeatures({
  columnFilteringFeature,
  globalFilteringFeature,
  rowSortingFeature,
  filteredRowModel: createFilteredRowModel(),
  sortedRowModel: createSortedRowModel(),
  sortFns: { basic: sortFn_basic, text: sortFn_text },
});

const minutesColumn: ColumnDef<typeof features, Player> = { accessorKey: "minutes", sortFn: "basic", header: "MIN", cell: ({ getValue }) => <span className="muted tabular">{getValue<number>()}</span> };

// DraftKings salaries are multiples of 100, so thousands with one decimal lose nothing; anything else keeps its full figure.
const shortMoney = (value: number) => value > 0 && value % 100 === 0 ? `$${(value / 1000).toFixed(1)}K` : money(value);

const blank = <span className="muted tabular" />;
const valueColumn: ColumnDef<typeof features, Player> = {
  id: "value", header: "PTS/$1K", sortFn: "basic", sortUndefined: "last",
  accessorFn: (player) => player.salary > 0 ? player.projection / (player.salary / 1000) : undefined,
  cell: ({ getValue }) => { const value = getValue<number | undefined>(); return value === undefined ? blank : <span className="muted tabular">{value.toFixed(2)}</span>; },
};
const ownColumn: ColumnDef<typeof features, Player> = {
  id: "ownership", header: "OWN", sortFn: "basic", sortUndefined: "last",
  accessorFn: (player) => player.ownership,
  cell: ({ getValue }) => { const value = getValue<number | undefined>(); return value === undefined ? blank : <span className="muted tabular">{value.toFixed(1)}%</span>; },
};

const chipLevel = (count: number, total: number) => count === total ? "all" : count * 2 >= total ? "most" : "some";

export function PlayerPool({ players, selected, lineupLabel, topLineups, activeCount, searchRef, onUpdatePlayer }: { players: Player[]; selected: Set<string>; lineupLabel: "Recommended lineup" | "Your lineup" | null; topLineups?: TopLineups; activeCount: number; searchRef: React.RefObject<HTMLInputElement | null>; onUpdatePlayer: (id: string, update: Partial<Player>) => void }) {
  const [query, setQuery] = useState("");
  const [positionFilter, setPositionFilter] = useState("All positions");
  const [teamFilter, setTeamFilter] = useState("All teams");
  const [sorting, setSorting] = useState<SortingState>([{ id: "projection", desc: true }]);
  // Decided from the full pool, not the filtered rows, so searching never shows or hides the column.
  const showMinutes = useMemo(() => players.some((player) => player.minutes !== 0), [players]);
  const showOwnership = useMemo(() => players.some((player) => player.ownership !== undefined), [players]);
  const lineupMark = (id: string) => lineupLabel && selected.has(id)
    ? <span className="lineup-mark" role="img" aria-label={`In ${lineupLabel.toLowerCase()}`} title={lineupLabel}><Check size={11} strokeWidth={3} aria-hidden="true" /></span>
    : null;
  const topChip = (id: string) => {
    const count = topLineups?.appearances.get(id);
    if (!topLineups || !count) return null;
    const label = `In ${count} of the pipeline's top ${topLineups.count} lineups`;
    return <span className="topn-chip" role="img" data-level={chipLevel(count, topLineups.count)} aria-label={label} title={`${label}. The pipeline builds them from the Sheet's required and ignored players, so they don't change with edits made here.`}>{count}/{topLineups.count}</span>;
  };
  const columns = useMemo<ColumnDef<typeof features, Player>[]>(() => [
    {
      accessorKey: "name", header: "Player", sortFn: "text",
      cell: ({ row }) => {
        const player = row.original;
        const initials = player.name.split(" ").slice(-2).map((part) => part[0]).join("");
        return <div className="player-cell"><div aria-hidden="true" className={`avatar avatar-${player.team.slice(0, 2).toLowerCase()}`}>{initials}</div><div className="player-text"><div className="player-name" title={player.name}>{player.name}</div><div className="player-meta"><div className="meta-text">{player.team} <span>·</span> {player.positions.join(" / ")}</div>{lineupMark(player.id)}{topChip(player.id)}</div></div></div>;
      },
    },
    { accessorKey: "salary", sortFn: "basic", header: "Salary", cell: ({ getValue }) => <span className="tabular"><span className="money-full">{money(getValue<number>())}</span><span className="money-short">{shortMoney(getValue<number>())}</span></span> },
    {
      accessorKey: "projection", sortFn: "basic", header: "FPTS",
      cell: ({ row, getValue }) => <label className="projection-edit"><input aria-label={`Projection for ${row.original.name}`} type="number" min="0" step="0.1" value={getValue<number>()} onChange={(event) => onUpdatePlayer(row.original.id, { projection: Number(event.target.value) })} /><span>pts</span></label>,
    },
    valueColumn,
    ...(showOwnership ? [ownColumn] : []),
    ...(showMinutes ? [minutesColumn] : []),
    {
      id: "actions", header: "",
      cell: ({ row }) => {
        const player = row.original;
        return <div className="row-actions">
          <button className={`icon-btn compact ${player.locked ? "is-locked" : ""}`} aria-label={`${player.locked ? "Unlock" : "Lock"} ${player.name}`} aria-pressed={player.locked} onClick={() => onUpdatePlayer(player.id, { locked: !player.locked, excluded: false })}><LockKeyhole size={15} /></button>
          <button className={`icon-btn compact ${player.excluded ? "is-excluded" : ""}`} aria-label={`${player.excluded ? "Include" : "Exclude"} ${player.name}`} aria-pressed={player.excluded} onClick={() => onUpdatePlayer(player.id, { excluded: !player.excluded, locked: false })}>{player.excluded ? <Check size={15} /> : <Ban size={15} />}</button>
        </div>;
      },
    },
  ], [onUpdatePlayer, showMinutes, showOwnership, selected, lineupLabel, topLineups]);

  const table = useTable({
    features: features,
    data: players,
    columns,
    state: { sorting, globalFilter: query },
    onSortingChange: setSorting,
    onGlobalFilterChange: setQuery,
    globalFilterFn: (row, _columnId, filter) => `${row.original.name} ${row.original.team} ${row.original.positions.join(" ")}`.toLowerCase().includes(String(filter).toLowerCase()),
  });
  const visibleRows = table.getRowModel().rows.filter(({ original: player }) => (positionFilter === "All positions" || player.positions.includes(positionFilter)) && (teamFilter === "All teams" || player.team === teamFilter));
  const teams = [...new Set(players.map((player) => player.team))].sort();

  return <div className="pool-panel panel">
    <div className="panel-heading"><div><div className="section-overline">01 <span>/</span> PLAYER POOL</div><h2>Slate players <span className="count-pill">{visibleRows.length}</span></h2></div></div>
    <div className="pool-toolbar"><label className="searchbox"><Search size={16} /><input ref={searchRef} aria-label="Search players" placeholder="Find a player or team…" value={query} onChange={(event) => setQuery(event.target.value)} /><kbd>/</kbd></label><div className="filter-wrap"><Filter size={14} /><select aria-label="Filter by position" value={positionFilter} onChange={(event) => setPositionFilter(event.target.value)}><option>All positions</option>{["PG", "SG", "SF", "PF", "C"].map((position) => <option key={position}>{position}</option>)}</select><ChevronDown size={13} /></div><div className="filter-wrap team-filter"><select aria-label="Filter by team" value={teamFilter} onChange={(event) => setTeamFilter(event.target.value)}><option>All teams</option>{teams.map((team) => <option key={team}>{team}</option>)}</select><ChevronDown size={13} /></div></div>
    <div className="table-scroll"><table className="player-table"><thead><tr>{table.getHeaderGroups()[0].headers.map((header) => <th key={header.id} className={header.id === "actions" ? "actions-head" : ""}><button className="th-button" onClick={header.column.getToggleSortingHandler()}>{flexRender(header.column.columnDef.header, header.getContext())}{header.column.getCanSort() && <ArrowDownUp size={11} className={header.column.getIsSorted() ? "sort-active" : "sort-icon"} />}{header.column.getIsSorted() === "desc" ? <span className="sr-only">sorted descending</span> : null}</button></th>)}</tr></thead><tbody>{visibleRows.map((row) => <tr key={row.id} className={`${selected.has(row.original.id) ? "in-lineup" : ""} ${row.original.locked ? "locked-row" : ""} ${row.original.excluded ? "excluded-row" : ""}`}>{row.getAllCells().map((cell) => <td key={cell.id}>{flexRender(cell.column.columnDef.cell, cell.getContext())}</td>)}</tr>)}</tbody></table>{visibleRows.length === 0 && <div className="empty-state"><Search size={20} /><strong>No players match</strong><span>Try a different name, team, or position.</span></div>}</div>
    {lineupLabel && <div className="lineup-legend"><span className="lineup-mark" aria-hidden="true"><Check size={11} strokeWidth={3} /></span><span>{lineupLabel}</span></div>}
    <div className="pool-footer"><span>Showing <strong>{visibleRows.length}</strong> of {activeCount} players</span><span className="pool-legend"><LockKeyhole size={12} /> locked <span className="legend-dot" /> excluded from pool</span></div>
  </div>;
}
