import { useMemo, useState } from "react";
import { Search } from "lucide-react";
import { formatNfl, NFL_COLUMNS, nflPositions, nflSlates, opponentText, ownershipAllZero, slateOf, sortNfl, type NflFile, type NflPlayer, type NflSource } from "./nfl";
import { OWNERSHIP_KEYS, phoneGroups, SORT_OPTIONS, type NflGroup } from "./nfl-columns";
import { firstDirection, PlayerName, SortHeader, usePhone, type Sort } from "./table-parts";

const SORT_LABELS = Object.fromEntries([...SORT_OPTIONS.main, ...SORT_OPTIONS.showdown]);

const Position = ({ player }: { player: NflPlayer }) => <span className="sheet-pos" data-pos={player.position}>{player.position}</span>;

function PlayerCell({ player }: { player: NflPlayer }) {
  return <td className="sheet-who">
    <PlayerName name={String(player.player)} shorten={player.position !== "DST"} />
    <small><Position player={player} />{[player.team, opponentText(player.opponent)].filter(Boolean).join(" ")}</small>
  </td>;
}

function StackedCell({ source, group, player, sortKey }: { source: NflSource; group: NflGroup; player: NflPlayer; sortKey: string }) {
  const value = (key: string, labelled: boolean) => {
    const column = NFL_COLUMNS[source].find((item) => item.key === key)!;
    const text = formatNfl(player[key], column.format);
    if (text === "") return null;
    return <span className={sortKey === key ? "sheet-sorted" : undefined}>{labelled && <span className="sr-only">{column.label} </span>}{text}</span>;
  };
  const [top, ...rest] = group.keys;
  // Main's two ownership numbers share the heading "Own", so both say which field they are.
  const labelTop = top === "small_own";
  let beneath: React.ReactNode = rest.map((key) => <span key={key}>{value(key, true)}</span>);
  if (group.id === "proj" && source === "main") {
    const [floor, ceiling] = [value("floor", true), value("ceiling", true)];
    // A lone end of the range says which it is: a bare dash before a number would read as a minus sign.
    if (floor && ceiling) beneath = <>{floor}<span aria-hidden="true">–</span><span className="sr-only">, </span>{ceiling}</>;
    else if (floor) beneath = <><span aria-hidden="true">floor </span>{floor}</>;
    else beneath = ceiling && <><span aria-hidden="true">ceil </span>{ceiling}</>;
  }
  return <td>{value(top, labelTop)}{rest.length > 0 && <small>{beneath}</small>}</td>;
}

export function NflTable({ source, file }: { source: NflSource; file: NflFile }) {
  const phone = usePhone();
  const slates = useMemo(() => nflSlates(file.players), [file]);
  const positions = useMemo(() => nflPositions(file.players), [file]);
  const [chosenSlate, setSlate] = useState(slates[0] ?? "");
  const [chosenPosition, setPosition] = useState("All");
  const [query, setQuery] = useState("");
  const [chosen, setSort] = useState<Sort>({ key: "projection", direction: "desc" });

  // A newer file may no longer have the chosen slate or position.
  const slate = slates.includes(chosenSlate) ? chosenSlate : slates[0] ?? "";
  const position = positions.includes(chosenPosition) ? chosenPosition : "All";

  // Ownership is judged on the whole slate, never on the filtered rows.
  const slatePlayers = useMemo(() => (source === "main" ? file.players : file.players.filter((player) => slateOf(player) === slate)), [file, source, slate]);
  const showOwnership = source === "main" || !ownershipAllZero(slatePlayers);
  const offered = (key: string) => showOwnership || !OWNERSHIP_KEYS.has(key);
  const sort: Sort = offered(chosen.key) ? chosen : { key: "projection", direction: "desc" };

  const needle = query.trim().toLowerCase();
  const rows = sortNfl(slatePlayers.filter((player) => (position === "All" || player.position === position) && String(player.player).toLowerCase().includes(needle)), sort.key, sort.direction);

  /** A header flips the order of whichever of its values is sorted, else sorts by its top one. */
  const onSort = (keys: string[]) => setSort(keys.includes(sort.key)
    ? { key: sort.key, direction: sort.direction === "asc" ? "desc" : "asc" }
    : { key: keys[0], direction: firstDirection(keys[0]) });

  const columns = NFL_COLUMNS[source].filter((column) => offered(column.key));
  const groups = phoneGroups(source, sort.key, showOwnership);

  return <div className={`nfl-body nfl-${source}${showOwnership ? "" : " nfl-no-own"}`}>
    <div className="sheet-controls">
      <label className="sheet-search"><Search size={16} aria-hidden="true" /><input type="search" aria-label="Search NFL players" placeholder="Search" autoComplete="off" value={query} onChange={(event) => setQuery(event.target.value)} /></label>
      {source === "showdown" && slates.length > 0 && <select className="sheet-select nfl-slate" aria-label="Slate" value={slate} onChange={(event) => setSlate(event.target.value)}>{slates.map((name) => <option key={name} value={name}>{name || "No slate"}</option>)}</select>}
      {phone && <label className="sheet-sort"><span>Sort</span><select className="sheet-select" value={sort.key} onChange={(event) => setSort({ key: event.target.value, direction: firstDirection(event.target.value) })}>{SORT_OPTIONS[source].filter(([key]) => offered(key)).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>}
      <div className="sheet-chips" role="group" aria-label="Position">{["All", ...positions].map((name) => <button key={name} type="button" aria-pressed={position === name} onClick={() => setPosition(name)}><span>{name}</span></button>)}</div>
    </div>
    {!showOwnership && <p className="sheet-note">Ownership hidden: all players are at 0%.</p>}
    {rows.length === 0
      ? <div className="sheet-empty">No players match.<br /><button type="button" onClick={() => { setQuery(""); setPosition("All"); }}>Clear search and position</button></div>
      : <div className="sheet-scroll"><table className="sheet-table">
        <thead><tr>{phone
          ? <><SortHeader labels={SORT_LABELS} className="sheet-who" keys={["player"]} label="Player" sort={sort} onSort={onSort} />
            {groups.map((group) => <SortHeader labels={SORT_LABELS} key={group.id} className={`nfl-col-${group.id}`} keys={group.keys} label={group.id === "ceiling" ? "Ceiling" : group.label} short={group.label} sub={group.sub} sort={sort} onSort={onSort} />)}</>
          : columns.map((column) => <SortHeader labels={SORT_LABELS} key={column.key} className={column.key === "player" ? "sheet-who" : column.format === "text" ? "sheet-text" : undefined} keys={[column.key]} label={column.label} sort={sort} onSort={onSort} />)}</tr></thead>
        <tbody>{rows.map((player, index) => <tr key={`${player.player}-${player.slate ?? ""}-${index}`}>{phone
          ? <><PlayerCell player={player} />{groups.map((group) => <StackedCell key={group.id} source={source} group={group} player={player} sortKey={sort.key} />)}</>
          : columns.map((column) => {
            if (column.key === "player") return <td key={column.key} className="sheet-who"><PlayerName name={String(player.player)} shorten={player.position !== "DST"} /></td>;
            if (column.key === "position") return <td key={column.key} className="sheet-text"><Position player={player} /></td>;
            const text = column.key === "opponent" ? opponentText(player.opponent) : formatNfl(player[column.key], column.format);
            return <td key={column.key} className={column.format === "text" ? "sheet-text" : undefined}><span className={sort.key === column.key ? "sheet-sorted" : undefined}>{text}</span></td>;
          })}</tr>)}</tbody>
      </table></div>}
  </div>;
}
