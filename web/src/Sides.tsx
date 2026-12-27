import "./sides.css";

/** A wide screen's page: the lineup column on the left, the chart and players on the right. */
export function Sides({ left, right }: { left: React.ReactNode; right: React.ReactNode }) {
  return <div className="sides">
    <div className="sides-left">{left}</div>
    <div className="sides-right">{right}</div>
  </div>;
}
