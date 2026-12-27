import "./skeleton.css";

const block = (width: number, height: number) => <span className="sk-block" style={{ width, height }} />;

/** Block widths for the name and the line under it, varied so the rows don't read as a ruled box. */
const NAMES = [[128, 84], [104, 70], [142, 92], [96, 76], [120, 88], [110, 66], [136, 80], [100, 72], [90, 84]];

/** Stands where a tab's total will be. */
export const SkeletonTotal = () => <span className="sk-total" aria-hidden="true">{block(74, 20)}</span>;

/** A lineup on its way, in the shape of its rows. Screen readers get the announcement instead. */
export function SkeletonLineup({ slots }: { slots: readonly string[] }) {
  return <table className="lt sk" aria-hidden="true">
    <thead><tr className="lt-cols"><th>Slot</th><th>Player</th></tr></thead>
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
