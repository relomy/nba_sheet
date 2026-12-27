import { Fragment, useMemo } from "react";
import { ChevronDown, Search } from "lucide-react";
import { isEdited, optionalColumns, PHONE_SORTS, SORT_LABELS, sortPlayers, spansDays, type SortKey } from "./nba";
import { InMark, Ownership, Positions, Salary, StateMark, TipoffTime, TopChip, TopKey, ValueText } from "./NbaPlayer";
import { nbaRowParts } from "./NbaLineup";
import { PlayerPanel, type RowEditor } from "./PlayerPanel";
import { LineupTable } from "./LineupTable";
import { ListHead, NoMatch } from "./player-list";
import { abovePrice, chartPlayers } from "./price-chart";
import type { TopLineups } from "./snapshot";
import { firstDirection, PlayerName, SortHeader, type Sort } from "./table-parts";
import type { LineupSession } from "./useLineupSession";

const POSITIONS = ["All", "PG", "SG", "SF", "PF", "C"];

export type Filters = { query: string; position: string; team: string; sort: Sort<SortKey> };
export const NO_FILTERS: Filters = { query: "", position: "All", team: "All", sort: { key: "projection", direction: "desc" } };

type Props = {
  session: Pick<LineupSession, "players" | "source">;
  top?: TopLineups;
  lineupIds: ReadonlySet<string>;
  lineupLabel: string;
  phone: boolean;
  filters: Filters;
  onFilters: (filters: Filters) => void;
  editor: RowEditor;
  searchRef: React.RefObject<HTMLInputElement | null>;
  /** The price chart, told which players the search and filters leave. */
  chart: (shown: ReadonlySet<string>) => React.ReactNode;
};

export function NbaPlayers({ session: { players, source }, top, lineupIds, lineupLabel, phone, filters, onFilters, editor: { open, onOpen, actions }, searchRef, chart }: Props) {
  // Columns are decided from the whole pool, so searching never shows or hides one.
  const { minutes: showMinutes, ownership: showOwnership } = optionalColumns(players);
  const offered = (key: SortKey) => !(key === "ownership" && !showOwnership) && !(key === "minutes" && !showMinutes) && !(key === "top" && !top) && (phone ? PHONE_SORTS.includes(key) : key !== "above");
  const sort = offered(filters.sort.key) ? filters.sort : NO_FILTERS.sort;

  // Rows keep their order while values are edited; only a new sort, a new snapshot or a remount (reset, return to the tab) reorders them.
  const order = useMemo(() => sortPlayers(players, sort.key, sort.direction, top, abovePrice(chartPlayers(players, source), lineupIds, false)).map((player) => player.id), [sort.key, sort.direction, source]);
  const days = spansDays(players);
  const byId = new Map(players.map((player) => [player.id, player]));
  const needle = filters.query.trim().toLowerCase();
  const rows = order.map((id) => byId.get(id)!).filter((player) =>
    (filters.position === "All" || player.positions.includes(filters.position))
    && (filters.team === "All" || player.team === filters.team)
    && `${player.name} ${player.team} ${player.positions.join(" ")}`.toLowerCase().includes(needle));
  const teams = [...new Set(players.map((player) => player.team))].sort();

  const onSort = (keys: SortKey[]) => onFilters({ ...filters, sort: keys.includes(sort.key)
    ? { key: sort.key, direction: sort.direction === "asc" ? "desc" : "asc" }
    : { key: keys[0], direction: firstDirection(keys[0]) } });
  const header = (keys: SortKey[], label: string, className: string, extra: { short?: string; sub?: string } = {}) =>
    <SortHeader keys={keys} label={label} labels={SORT_LABELS} sort={sort} onSort={onSort} className={className} {...extra} />;
  const sorted = (key: SortKey) => (sort.key === key ? "sheet-sorted" : undefined);
  const columns = 7 + Number(showOwnership) + Number(showMinutes) + Number(Boolean(top));
  const parts = nbaRowParts(source, top);
  const list = () => <LineupTable list label="Players" own={parts.ownHead} open={open} onOpen={onOpen}
    head={<ListHead count={rows.length}>
      {header(["salary", "value"], "Salary", "nba-col-salary", { sub: "/$1K" })}
      {showOwnership && header(["ownership"], "Ownership", "nba-col-own", { short: "Own" })}
      {header(showMinutes ? ["projection", "minutes"] : ["projection"], "Projection", "nba-col-proj", { short: "Proj", ...(showMinutes ? { sub: "min" } : {}) })}
    </ListHead>}
    rows={rows.map((player) => ({
      ...parts.row(player), slot: player.positions[0], isNew: false, inLineup: lineupIds.has(player.id) ? lineupLabel : undefined,
      panel: <PlayerPanel player={player} source={source.get(player.id)!} top={top} actions={actions} unedited="as published" />,
    }))} />;

  return <>
    <div className="sheet-controls nba-controls">
      <label className="sheet-search"><Search size={16} aria-hidden="true" /><input ref={searchRef} type="search" aria-label="Search players" placeholder="Search" autoComplete="off" aria-keyshortcuts="/" value={filters.query} onChange={(event) => onFilters({ ...filters, query: event.target.value })} /></label>
      <select className="sheet-select nba-team" aria-label="Team" value={filters.team} onChange={(event) => onFilters({ ...filters, team: event.target.value })}>
        <option value="All">Team</option>{teams.map((team) => <option key={team}>{team}</option>)}
      </select>
      {phone && <select className="sheet-select nba-sort" aria-label="Sort" value={sort.key} onChange={(event) => {
        const key = PHONE_SORTS.find((offer) => offer === event.target.value)!;
        onFilters({ ...filters, sort: { key, direction: firstDirection(key) } });
      }}>
        {PHONE_SORTS.filter(offered).map((key) => <option key={key} value={key}>{key === "value" ? "Pts/$1K" : SORT_LABELS[key]}</option>)}
      </select>}
      <div className="sheet-chips" role="group" aria-label="Position">{POSITIONS.map((position) => <button key={position} type="button" aria-pressed={filters.position === position} onClick={() => onFilters({ ...filters, position })}><span>{position}</span></button>)}</div>
    </div>
    {chart(new Set(rows.map((player) => player.id)))}
    {!phone && <div className="nba-legend">
      <span className="nba-key"><InMark />{lineupLabel}</span>
      {top && <TopKey top={top} />}
    </div>}
    <p className="sr-only" role="status">{rows.length} {rows.length === 1 ? "player" : "players"} shown</p>
    {rows.length === 0
      ? <NoMatch advice="Try another position or team." onClear={() => onFilters({ ...NO_FILTERS, sort: filters.sort })} />
      : phone ? list()
      : <div className="sheet-scroll"><table className="sheet-table nba-table" aria-label="Players">
        <thead><tr>
          {header(["name"], "Player", "sheet-who")}
          {header(["position"], "Position", "sheet-text", { short: "Pos" })}
          {header(["team"], "Team", "sheet-text")}
          {header(["salary"], "Salary", "nba-col-salary")}
          {header(["value"], "Points per $1K", "nba-col-value", { short: "Pts/$1K" })}
          {header(["projection"], "Projection", "nba-col-proj", { short: "Proj" })}
          {showMinutes && header(["minutes"], "Minutes", "nba-col-min", { short: "Min" })}
          {showOwnership && header(["ownership"], "Ownership", "nba-col-own", { short: "Own" })}
          {top && header(["top"], "Top lineups", "nba-col-top", { short: `Top ${top.count}` })}
          <th scope="col" className="nba-col-edit"><span className="sr-only">Edit</span></th>
        </tr></thead>
        <tbody>{rows.map((player) => {
          const original = source.get(player.id)!;
          const edited = isEdited(player, original) ? "nba-edited" : "";
          const isOpen = open === player.id;
          const inLineup = lineupIds.has(player.id);
          const salary = <span className={sorted("salary")}><Salary value={player.salary} /></span>;
          const projection = <span className={`${sorted("projection") ?? ""} ${edited}`}>{player.projection.toFixed(1)}{edited && <span className="sr-only"> edited</span>}</span>;
          return <Fragment key={player.id}>
            <tr data-player={player.id} className={`nba-row ${player.excluded ? "nba-excluded" : ""} ${isOpen ? "nba-open" : ""}`} onClick={() => onOpen(isOpen ? null : player.id)}>
              <td className="sheet-who">
                <span className="nba-name"><StateMark player={player} /><PlayerName name={player.name} />{inLineup && <><InMark /><span className="sr-only">{lineupLabel}</span></>}</span>
                {player.tipoff && <small className="nba-sub"><Positions player={player} /> {player.team}<TipoffTime player={player} days={days} short={false} /></small>}
              </td>
              <td className="sheet-text"><span className={sorted("position")}><Positions player={player} /></span></td>
              <td className="sheet-text"><span className={sorted("team")}>{player.team}</span></td>
              <td>{salary}</td>
              <td><span className={sorted("value")}><ValueText player={player} /></span></td>
              <td>{projection}</td>
              {showMinutes && <td><span className={sorted("minutes")}>{player.minutes}</span></td>}
              {showOwnership && <td><span className={sorted("ownership")}><Ownership player={player} /></span></td>}
              {top && <td><TopChip id={player.id} top={top} /></td>}
              <td className="nba-col-edit"><button type="button" aria-description={[player.locked && "Locked", player.excluded && "Excluded", inLineup && lineupLabel].filter(Boolean).join(", ") || undefined} aria-expanded={isOpen} aria-label={`Edit ${player.name}`}><ChevronDown size={16} aria-hidden="true" /></button></td>
            </tr>
            {isOpen && <tr className="nba-panel-row"><td colSpan={columns}><PlayerPanel player={player} source={original} top={top} actions={actions} unedited="as published" /></td></tr>}
          </Fragment>;
        })}</tbody>
      </table></div>}
  </>;
}
