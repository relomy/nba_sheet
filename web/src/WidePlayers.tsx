import { Fragment } from "react";
import { type Player } from "./model";
import { LineupTable, type LineupRow } from "./LineupTable";
import { Salary } from "./NbaPlayer";
import "./player-table.css";

/** A column after the player's name: its grid track, its heading and each row's cell. */
export type WideColumn = { track: string; head: React.ReactNode };

export const Cell = ({ children, className = "lt-num" }: { children: React.ReactNode; className?: string }) =>
  <td role="cell" className={className}>{children}</td>;

export const SalaryCell = ({ player }: { player: Player }) => <Cell>{Number.isFinite(player.salary) && <Salary value={player.salary} />}</Cell>;

export const ProjectionCell = ({ player, edited }: { player: Player; edited: boolean }) => <Cell className="lt-proj">
  <span className={edited ? "lt-edited" : undefined}>{Number.isFinite(player.projection) ? player.projection.toFixed(1) : ""}{edited && <span className="sr-only"> edited</span>}</span>
</Cell>;

/** The players beside the lineup: the same rows, with a column for each value rather than stacked ones. */
export function WidePlayers({ position, name, columns, rows, open, onOpen }: {
  /** The headings over the position badge and the name. */
  position: React.ReactNode; name: React.ReactNode;
  columns: WideColumn[];
  rows: LineupRow[];
  open: string | null;
  onOpen: (id: string | null) => void;
}) {
  return <LineupTable list label="Players" className="lt-wide" own="" open={open} onOpen={onOpen} rows={rows.map((row) => ({ ...row, shorten: false }))}
    columns={["var(--w-pos)", "minmax(0,1fr)", ...columns.map((column) => column.track)]}
    head={<>{position}{name}{columns.map((column) => <Fragment key={column.track}>{column.head}</Fragment>)}</>} />;
}
