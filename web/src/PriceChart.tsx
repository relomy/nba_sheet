import { memo, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { Player } from "./model";
import { placeNames } from "./chart-names";
import { nearest, plot, SIZES, type ChartSize, type PriceChart as Chart } from "./price-chart";
import "./price-chart.css";

type Mark = { id: string; state: "lineup" | "excluded" | "other"; dim: boolean; cx: number; cy: number; r: number; fill: string; stroke: string; strokeWidth: number; opacity: number };
/** What was last drawn, kept by the view so a chart that moves to another tab carries on from there. */
export type ChartMemory = React.RefObject<Map<string, Mark>>;

export type PriceChartProps = {
  /** The pool with the user's edits. */
  players: Player[];
  chart: Chart | null;
  lineup: ReadonlySet<string>;
  /** Who the Players page's search and filters leave; absent where there are none. */
  shown?: ReadonlySet<string>;
  solving: boolean;
  /** Absent where no player's panel can open, and then the chart offers no Edit. */
  onEdit?: (id: string) => void;
  memory: ChartMemory;
  size?: ChartSize;
};

const POSITION_TOKENS: Record<string, string> = { PG: "g", SG: "g", SF: "f", PF: "f", C: "c" };
const colour = (position: string) => `var(--pos-${POSITION_TOKENS[position] ?? position.toLowerCase()})`;
/** Above this many dots the unlit ones are drawn smaller and fainter. */
const CROWD = 120;
const thousands = (value: number) => `$${(value / 1000).toFixed(1)}K`;

const Dots = memo(function Dots({ marks }: { marks: Mark[] }) {
  const layer = useRef<SVGGElement>(null);
  // Lineup and excluded dots go on top. The others are moved beneath them: a moved dot loses its transition, and these have none to lose.
  useLayoutEffect(() => {
    const group = layer.current!;
    const first = group.querySelector(':not([data-state="other"])');
    for (let node = first?.nextElementSibling; node;) {
      const next = node.nextElementSibling;
      if (node.getAttribute("data-state") === "other") group.insertBefore(node, first!);
      node = next;
    }
  }, [marks]);
  return <g ref={layer}>{marks.map((mark) => <circle key={mark.id} data-dot={mark.id} data-state={mark.state} data-dim={mark.dim || undefined}
    cx={mark.cx} cy={mark.cy} r={mark.r} fill={mark.fill} stroke={mark.stroke} strokeWidth={mark.strokeWidth} opacity={mark.opacity} />)}</g>;
});

/** Projection against salary: a visual extra over the rows, which carry every value it shows. */
export function PriceChart({ players, chart, lineup, shown, solving, onEdit, memory, size = "small" }: PriceChartProps) {
  const svg = useRef<SVGSVGElement>(null);
  const [width, setWidth] = useState(0);
  const [settled, setSettled] = useState(false);
  const [scrubbed, setScrubbed] = useState<string | null>(null);
  const touching = useRef(false);
  const lineupKey = [...lineup].join();
  const drawn = chart !== null;

  useLayoutEffect(() => {
    const element = svg.current;
    if (!element) return;
    // A hidden page has no width; it keeps the last one it had.
    const measure = () => setWidth((last) => element.clientWidth || last || 360);
    measure();
    if (typeof ResizeObserver !== "function") return;
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, [drawn]);

  const plotted = useMemo(() => (chart && width ? plot(chart, width, size) : null), [chart, width, size]);
  const marks = useMemo((): Mark[] => {
    if (!plotted) return [];
    const byId = new Map(players.map((player) => [player.id, player]));
    const filtered = Boolean(shown) && plotted.points.some((point) => !shown!.has(point.id));
    const { dot, lineup: lit } = SIZES[size];
    return plotted.points.map(({ id, x, y }) => {
      const player = byId.get(id)!;
      const state = player.excluded ? "excluded" : lineup.has(id) ? "lineup" : "other";
      const matched = filtered && shown!.has(id);
      const dim = filtered && !matched;
      const faint = plotted.points.length > CROWD && state === "other" && !matched;
      return {
        id, state, dim, cx: x, cy: y,
        r: state === "excluded" ? 2.6 : state === "lineup" ? lit : faint ? 2.5 : dot,
        opacity: dim ? 0.22 : faint ? 0.7 : 1,
        fill: state === "excluded" ? "none" : state === "lineup" || matched ? colour(player.positions[0] ?? "") : "var(--dot)",
        stroke: state === "excluded" ? "var(--danger)" : state === "lineup" ? "var(--surface)" : "none",
        strokeWidth: state === "excluded" ? 1.4 : 1.5,
      };
    });
  }, [plotted, players, shown, lineupKey, size]);

  // Dots are first drawn where they last were, or grow from the line, so that they move to their places.
  const from = useMemo(() => (settled || !plotted ? marks : marks.map((mark) => memory.current.get(mark.id) ?? { ...mark, cy: plotted.mid, r: 0 })), [settled, marks]);
  useLayoutEffect(() => {
    if (settled) memory.current = new Map(marks.map((mark) => [mark.id, mark]));
    else if (marks.length) {
      svg.current!.getBoundingClientRect();
      setSettled(true);
    }
  }, [settled, marks]);

  useEffect(() => { if (solving) setScrubbed(null); }, [solving]);
  useEffect(() => {
    const lift = () => { touching.current = false; };
    window.addEventListener("pointerup", lift);
    window.addEventListener("pointercancel", lift);
    return () => { window.removeEventListener("pointerup", lift); window.removeEventListener("pointercancel", lift); };
  }, []);

  // The large chart names the lineup's players, where their dots have landed.
  const names = useMemo(() => {
    if (size !== "large") return [];
    const byId = new Map(players.map((player) => [player.id, player.name]));
    const at = (mark: Mark) => ({ x: mark.cx, y: mark.cy });
    return placeNames(marks.filter((mark) => mark.state === "lineup").map((mark) => ({ ...at(mark), name: byId.get(mark.id)! })), width, SIZES[size].height,
      marks.filter((mark) => mark.state !== "lineup").map(at));
  }, [marks, size]);

  if (!chart) return null;

  const { height, pad, ring, above } = SIZES[size];
  const pick = (event: React.PointerEvent) => {
    if (!plotted) return;
    const box = svg.current!.getBoundingClientRect();
    setScrubbed(nearest(plotted.points, event.clientX - box.left, event.clientY - box.top, shown) ?? null);
  };
  const point = plotted?.points.find(({ id }) => id === scrubbed);
  const player = point && players.find(({ id }) => id === scrubbed);
  const over = player ? chart.dots.find(({ id }) => id === scrubbed)!.over : 0;

  return <>
    <div className={`price-chart pc-${size}`} aria-hidden="true">
      <svg ref={svg} viewBox={`0 0 ${width || 360} ${height}`}
        onPointerDown={(event) => { touching.current = true; pick(event); }}
        onPointerMove={(event) => { if (touching.current || event.pointerType === "mouse") pick(event); }}>
        {plotted && <>
          <line className="pc-line" x1={pad - 4} x2={width - pad + 4} y1={plotted.mid} y2={plotted.mid} />
          <text x={width - 12} y={above} textAnchor="end">Better than the price</text>
          <text x={12} y={height - 4}>{thousands(chart.low).replace(".0", "")}</text>
          <text x={width / 2} y={height - 4} textAnchor="middle">salary</text>
          <text x={width - 12} y={height - 4} textAnchor="end">{thousands(chart.high)}</text>
        </>}
        <Dots marks={from} />
        {names.map((name) => <text key={`${name.text} ${name.x} ${name.y}`} className="pc-name" x={name.x} y={name.y} textAnchor={name.anchor}>{name.text}</text>)}
        {point && <g className="pc-scrub">
          <circle cx={point.x} cy={point.y} r={ring} />
          <line x1={point.x} x2={point.x} y1={point.y + ring} y2={height - 16} />
        </g>}
      </svg>
      <div className={`pc-tip${player ? " on" : ""}`}>
        {player && <>
          <b>{player.name}</b>
          <span>{thousands(player.salary)}</span>
          <span>{Number.isFinite(player.projection) ? player.projection.toFixed(1) : "–"} pts, <b>{over >= 0 ? "+" : "−"}{Math.abs(over).toFixed(1)}</b></span>
          {/* Out of the tab order and never focused, since this is hidden from screen readers: the rows offer the same way in. */}
          {onEdit && <button type="button" tabIndex={-1} onMouseDown={(event) => event.preventDefault()} onClick={() => onEdit(player.id)}>Edit</button>}
        </>}
      </div>
    </div>
    <p className="sr-only">Chart of each player's projected points against salary. The same numbers are in the player rows.</p>
  </>;
}
