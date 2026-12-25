# Dashboard design rules

For changes to what the dashboard shows. Colour values are the tokens in [`web/src/base.css`](web/src/base.css); screenshot requirements are in [`docs/TESTING.md`](docs/TESTING.md#ui-changes).

## Colour

Position labels colour their own text:

| Token | NBA | NFL | Also used for |
| --- | --- | --- | --- |
| `--accent-color` | PG, SG | WR | the accent, below |
| `--success` | SF, PF | RB | the in-lineup check |
| `--danger` | C | QB | errors, stale data |
| `--warning` | | TE | aging data, the Example data tag, warning banners |
| `--muted-text` | | K, DST | secondary text |

- The accent marks the brand, the focus ring, the primary action (Optimize) and the sorted column. PG, SG and WR share its token, so changing the accent recolours them too unless they get their own.
- Pair every state with text, a shape or an icon, so colour is never the only signal: the check for in-lineup, "Stale · 2d old", the lock and ban icons, a dotted underline for an edited projection, an arrow on the sorted column.
- Selection stays neutral: tabs raise the selected segment, and pressed chips and toggles invert text and page colours.
- Colour marks position and state. Numbers get no heatmap.

## Layout

- Design for a phone first: no sideways scrolling, and the key numbers sit beside the player's name, readable together.
- Phone rows are two lines, in both sports, with the second value stacked under the first. The wider player tables give each value its own column.
- A tap opens a row to edit it. Editing controls live in that panel: inline controls made NBA rows 73px tall and crowded.
- The header is the same on every page. Below it, Lineup | Players sits beside the page title in both sports and opens on Lineup unless the user's "Open … on" setting says otherwise.
- Built-in | Mine is visible on the lineup even before a lineup is built. Hidden until then, users could not find Mine.
- Keep the space above the lineup small, so a whole lineup fits on one phone screen. On phones, points, salary, Copy and CSV share one row.

## Rejected

- **One-line rows that expand:** hid ownership, floor and ceiling.
- **A board ranked with floor–ceiling range bars:** its controls pushed players down.
- **Faint grey marks or thin side bars** for lineup and top-lineup membership: they went unnoticed. The green check and the "4/5" badge replaced them.
- **A violet palette inspired by Sentry** (mocked, then dropped by the owner, who gave no reasons; these are the agents'): solid violet tabs pulled the eye from the players, dark surfaces got flatter, and violet sat close to the guard blue.
