import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { Tab } from "./OpenOn";
import "./price-chart.css";
import "./skeleton.css";
import { Sides } from "./Sides";

const block = (width: number, height: number) => <span className="sk-block" style={{ width, height }} />;

/** Block widths for the name and the line under it, varied so the rows don't read as a ruled box. */
const NAMES = [[128, 84], [104, 70], [142, 92], [96, 76], [120, 88], [110, 66], [136, 80], [100, 72], [90, 84]];
const CHART_DOTS = 22;

/** Whether something has been waited for long enough to show it, so quick work doesn't flash a skeleton. */
export function useSlow(waiting: boolean): boolean {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    if (!waiting) return;
    const timer = setTimeout(() => setSlow(true), 300);
    return () => { clearTimeout(timer); setSlow(false); };
  }, [waiting]);
  return waiting && slow;
}

/** Stands where a tab's total will be. */
export const SkeletonTotal = () => <span className="sk-total" aria-hidden="true">{block(74, 20)}</span>;

/** Stands in the heading line for the start and the data's age. */
export const SkeletonLine = ({ width }: { width: number }) => <span className="sk-line" aria-hidden="true">{block(width, 11)}</span>;

/** A lineup on its way, in the shape of its rows. Screen readers get the announcement instead. */
export function SkeletonLineup({ slots, head = "Slot", held }: {
  slots: readonly string[]; head?: "Slot" | "Pos";
  /** Set where the rows stand at once and their grey bars follow: true until they do. */
  held?: boolean;
}) {
  return <table className={`lt sk${held === undefined ? "" : held ? " sk-wait sk-held" : " sk-wait"}`} aria-hidden="true">
    <thead><tr className="lt-cols"><th>{head}</th><th>Player</th></tr></thead>
    <tbody>{slots.map((slot, index) => {
      const [name, under] = NAMES[index];
      return <tr key={index} className={`lt-row${slot === "CPT" ? " lt-cpt" : ""}`}>
        <td className="lt-slot"><span>{slot}</span></td>
        <td className="lt-who">{block(name, 11)}{block(under, 8)}</td>
        <td>{block(38, 10)}{block(24, 8)}</td>
        <td>{block(34, 10)}</td>
        <td>{block(40, 14)}{block(30, 8)}</td>
      </tr>;
    })}</tbody>
  </table>;
}

/** Where the empty chart's line and dots go, as the real chart sizes them. */
const CHARTS = {
  small: { height: 100, line: 60, dots: CHART_DOTS, r: 3.1 },
  large: { height: 236, line: 130, dots: 34, r: 4 },
};

/** The chart before there is anyone to put on it: its line, with dots waiting. */
function SkeletonChart({ size = "small" }: { size?: keyof typeof CHARTS }) {
  const { height, line, dots, r } = CHARTS[size];
  const svg = useRef<SVGSVGElement>(null);
  const [width, setWidth] = useState(362);
  useLayoutEffect(() => { setWidth(svg.current?.clientWidth || 362); }, []);
  return <div className={`price-chart pc-${size} sk-chart`} aria-hidden="true">
    <svg ref={svg} viewBox={`0 0 ${width} ${height}`}>
      <line className="pc-line" x1={12} x2={width - 12} y1={line} y2={line} />
      {Array.from({ length: dots }, (_, index) =>
        <circle key={index} cx={22 + (index * (width - 44)) / (dots - 1)} cy={line} r={r} style={{ animationDelay: `${index * 55}ms` }} />)}
    </svg>
  </div>;
}

/** The search, team and position row, laid out unseen so that nothing moves when it arrives. */
const HeldControls = ({ positions }: { positions: readonly string[] }) => <div className="sheet-controls nba-controls" style={{ visibility: "hidden" }} aria-hidden="true">
  <div className="sheet-filters">
    <label className="sheet-search"><input type="search" disabled /></label>
    <select className="sheet-select nba-team" disabled><option>Team</option></select>
  </div>
  <div className="sheet-chips">{positions.map((position) => <button key={position} type="button" disabled><span>{position}</span></button>)}</div>
</div>;

const PlayerRows = () => <SkeletonLineup head="Pos" slots={Array<string>(9).fill("")} />;

/** The page that is coming, before its data: everything in the place the real page has it. */
export function LineupLoading({ slots, positions, tab, wide }: { slots: readonly string[]; positions: readonly string[]; tab: Tab; wide: boolean }) {
  const players = <div className="lineup-page"><SkeletonChart size={wide ? "large" : "small"} />{wide && <HeldControls positions={positions} />}<PlayerRows /></div>;
  const lineup = <div className="lineup-page viewing-builtin">
    <div className="duo" aria-hidden="true">
      <span className="duo-tab duo-on">Built-in<span className="duo-total"><SkeletonTotal /></span></span>
      <span className="duo-tab">Mine<span className="duo-total"><span className="duo-none">not built yet</span></span></span>
    </div>
    <div className="meta" aria-hidden="true">{block(120, 11)}</div>
    {!wide && <SkeletonChart />}
    <SkeletonLineup slots={slots} />
  </div>;
  return wide ? <Sides left={lineup} right={players} /> : tab === "players" ? players : lineup;
}
