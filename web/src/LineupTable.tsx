import { Fragment } from "react";
import { Ban, Lock } from "lucide-react";
import { shortMoney, money, type Player } from "./model";
import { PlayerName } from "./table-parts";

/** One slot of a lineup, as its row shows it. */
export type LineupRow = {
  slot: string;
  /** The player with the numbers of this slot, and with the user's own choices. */
  player: Player;
  held: Player;
  /** The position that gives the row its colour. */
  position: string;
  shorten?: boolean;
  isNew: boolean;
  edited: boolean;
  /** The second line, each piece set apart. */
  sub: React.ReactNode;
  value: string;
  /** One ownership figure, or two stacked. Unused when the table has no ownership. */
  own?: React.ReactNode;
  /** Under the projection: minutes, ceiling or the captain's multiple. */
  under?: string;
  range?: { floor: number; ceiling: number; scale: number };
  panel: React.ReactNode;
};

type Props = {
  label: string;
  rows: LineupRow[];
  /** What the second lines of the Salary, Own and Proj headings say; `own` is null without an ownership column. */
  own: string | null;
  under: string;
  className?: string;
  open: string | null;
  onOpen: (id: string | null) => void;
};

function Mark({ player }: { player: Player }) {
  if (!player.captain && !player.locked && !player.excluded) return null;
  const label = player.captain ? "Captain pick" : player.locked ? "Locked" : "Excluded";
  return <span className="lt-mark" role="img" aria-label={label}>
    {player.excluded && !player.captain && !player.locked ? <Ban size={14} strokeWidth={2.4} aria-hidden="true" /> : <Lock size={13} strokeWidth={2.6} aria-hidden="true" />}
  </span>;
}

const percent = (value: number, scale: number) => `${Math.min(100, Math.max(0, (value / scale) * 100))}%`;

/** Floor to ceiling, with a mark at the projection. */
function Range({ range: { floor, ceiling, scale }, projection }: { range: NonNullable<LineupRow["range"]>; projection: number }) {
  return <span className="lt-range" role="img" aria-label={`Floor ${floor.toFixed(1)}, ceiling ${ceiling.toFixed(1)}`}>
    <i style={{ left: percent(floor, scale), width: percent(ceiling - floor, scale) }} />
    {Number.isFinite(projection) && <u style={{ left: `calc(${percent(projection, scale)} - 1.5px)` }} />}
  </span>;
}

/** The lineup's rows. The roles are spelt out because the rows are laid out as grids. */
export function LineupTable({ label, rows, own, under, className = "", open, onOpen }: Props) {
  return <table role="table" className={`lt ${own === null ? "lt-no-own" : ""} ${className}`} aria-label={label}>
    <thead role="rowgroup"><tr role="row" className="lt-cols">
      <th role="columnheader" scope="col">Slot</th>
      <th role="columnheader" scope="col">Player</th>
      <th role="columnheader" scope="col">Salary<small>/$1K</small></th>
      {own !== null && <th role="columnheader" scope="col">Own<small>{own}</small></th>}
      <th role="columnheader" scope="col">Proj<small>{under}</small></th>
    </tr></thead>
    <tbody role="rowgroup">{rows.map((row) => {
      const { player, held, slot } = row;
      const isOpen = open === player.id;
      const sub = `lineup-sub-${player.id}`;
      return <Fragment key={player.id}>
        <tr role="row" data-pos={row.position} data-player={player.id} className={`lt-row ${slot === "CPT" ? "lt-cpt" : ""} ${held.excluded ? "lt-excluded" : ""} ${isOpen ? "lt-open" : ""}`} onClick={() => onOpen(isOpen ? null : player.id)}>
          <td role="cell" className="lt-slot"><span>{slot}</span></td>
          <td role="cell" className="lt-who">
            <button type="button" className="lt-name" aria-expanded={isOpen} aria-label={`Edit ${player.name}`} aria-describedby={sub}>
              <span className="lt-first"><Mark player={held} /><PlayerName name={player.name} shorten={row.shorten} />{row.isNew && <em>New</em>}</span>
              <small id={sub} className="lt-sub">{row.sub}
                {held.excluded && <span className="sr-only"> Excluded</span>}
                {held.locked && !held.captain && <span className="sr-only"> Locked</span>}
                {row.isNew && <span className="sr-only"> New</span>}</small>
            </button>
          </td>
          <td role="cell" className="lt-num"><span aria-hidden="true">{shortMoney(player.salary)}</span><span className="sr-only">{money(player.salary)}</span>
            <small><span className="sr-only">Points per $1K </span>{row.value}</small></td>
          {own !== null && <td role="cell" className="lt-num">{row.own}</td>}
          <td role="cell" className="lt-proj">
            <span className={row.edited ? "lt-edited" : undefined}>{Number.isFinite(player.projection) ? player.projection.toFixed(1) : ""}{row.edited && <span className="sr-only"> edited</span>}</span>
            {row.under && <small>{row.under}</small>}
            {row.range && <Range range={row.range} projection={player.projection} />}
          </td>
        </tr>
        {isOpen && <tr role="row" className="lt-panel"><td role="cell" colSpan={own === null ? 4 : 5}>{row.panel}</td></tr>}
      </Fragment>;
    })}</tbody>
  </table>;
}
