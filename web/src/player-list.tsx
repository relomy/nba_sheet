import "./player-list.css";

/** The column headings of the phone's player list; `children` are the sortable ones after the count. */
export const playerCount = (count: number) => `${count} ${count === 1 ? "player" : "players"}`;

export function ListHead({ count, children }: { count: number; children: React.ReactNode }) {
  return <>
    <th role="columnheader" scope="col">Pos</th>
    <th role="columnheader" scope="col">{playerCount(count)}</th>
    {children}
  </>;
}

export function NoMatch({ advice, onClear }: { advice: string; onClear: () => void }) {
  return <div className="lineup-empty">
    <h2>No players match</h2>
    <p>{advice}</p>
    <button type="button" onClick={onClear}>Clear search and filters</button>
  </div>;
}
