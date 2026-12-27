import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { Tab } from "./OpenOn";
import "./price-chart.css";
import "./skeleton.css";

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
export function SkeletonLineup({ slots, head = "Slot" }: { slots: readonly string[]; head?: "Slot" | "Pos" }) {
  return <table className="lt sk" aria-hidden="true">
    <thead><tr className="lt-cols"><th>{head}</th><th>Player</th></tr></thead>
    <tbody>{slots.map((slot, index) => {
      const [name, under] = NAMES[index];
      return <tr key={index} className="lt-row">
        <td className="lt-slot"><span>{slot}</span></td>
        <td className="lt-who">{block(name, 11)}{block(under, 8)}</td>
        <td>{block(38, 10)}{block(24, 8)}</td>
        <td>{block(34, 10)}</td>
        <td>{block(40, 14)}{block(30, 8)}</td>
      </tr>;
    })}</tbody>
  </table>;
}

/** The chart before there is anyone to put on it: its line, with dots waiting. */
function SkeletonChart() {
  const svg = useRef<SVGSVGElement>(null);
  const [width, setWidth] = useState(362);
  useLayoutEffect(() => { setWidth(svg.current?.clientWidth || 362); }, []);
  return <div className="price-chart pc-small sk-chart" aria-hidden="true">
    <svg ref={svg} viewBox={`0 0 ${width} 100`}>
      <line className="pc-line" x1={12} x2={width - 12} y1={60} y2={60} />
      {Array.from({ length: CHART_DOTS }, (_, index) =>
        <circle key={index} cx={22 + (index * (width - 44)) / (CHART_DOTS - 1)} cy={60} r={3.1} style={{ animationDelay: `${index * 55}ms` }} />)}
    </svg>
  </div>;
}

/** The page that is coming, before its data: everything in the place the real page has it. */
export function LineupLoading({ slots, tab }: { slots: readonly string[]; tab: Tab }) {
  return <div className="lineup-page viewing-builtin">
    {tab === "players"
      ? <><SkeletonChart /><SkeletonLineup head="Pos" slots={Array<string>(9).fill("")} /></>
      : <>
        <div className="duo" aria-hidden="true">
          <span className="duo-tab duo-on">Built-in<span className="duo-total"><SkeletonTotal /></span></span>
          <span className="duo-tab">Mine<span className="duo-total"><span className="duo-none">not built yet</span></span></span>
        </div>
        <div className="meta" aria-hidden="true">{block(120, 11)}</div>
        <SkeletonChart />
        <SkeletonLineup slots={slots} />
      </>}
  </div>;
}
