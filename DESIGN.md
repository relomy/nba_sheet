# Dashboard design rules

Colour values are the tokens in [`web/src/base.css`](web/src/base.css). Check
every change against the widths and screenshots in
[`docs/TESTING.md`](docs/TESTING.md#ui-changes).

## Page

- Head every page with the sports, "NBA NFL": the heading and the sport switch.
  There is no header bar, wordmark or logo. The line under it names what is on
  screen: the slate (a menu for NFL), its start time and the data's age.
- Set everything in Geist, bundled with the app, with tabular figures.
- The lineup is the answer: each lineup's total sits large on its Built-in or
  Mine tab, and Mine shows its difference from Built-in.
- Keep Built-in | Mine visible even before a lineup is built; users could not
  find Mine when it was hidden.
- A row is a slot or position badge, the name, the values and a large
  projection. NFL Main rows add a floor-to-ceiling bar, and the Showdown
  captain row stands larger than the rest.
- The price chart shows each projection against what that salary usually buys.
  It is an extra: every value on it is also in the rows.

## Freshness

- The heading line says both when the data was updated and when we last
  checked: "ETR 2h ago · checked 3m". Tapping it opens Slate details on a
  timeline with the exact ET times.
- Amber means a check is overdue or failing, or an update is delayed, never that
  the data is a few hours old. Only a real status can produce it. NBA's quiet
  hours and NFL's off-season are neutral: "checks resume 12 PM".
- Newer data says whether to wait, act or worry: "update on the way" (neutral),
  "update ready" (accent) or "update delayed" (amber). Anything newer that can
  be loaded reads as ready, with a Load in Slate details. Nothing loads by
  itself: a lineup must not change while someone reads or copies it.
- NFL is checked a few times a day, so between checks its line reads as up to
  date ("checked 3h") while the next check is within six days.
- Claim nothing the status doesn't say: without one, show the data's time alone,
  and tick only a check known to have seen nothing newer.
- Data over a day old still has its banner, which catches the wrong slate. Its
  amber warning that the data's time is ahead of the device's clock is the one
  amber here that needs no status.
- On a phone the line has its own row under the slate's name, so nothing moves
  when the state changes. Wider, it wraps only where the two don't fit.

## Colour

- Positions have their own `--pos-*` tokens, apart from the accent and status
  colours. NBA and NFL use them, so check both pages.
- The blue accent marks focus and the primary action. The sorted column's
  heading takes the normal text colour and an arrow. Numbers stay in the text
  colours.
- Pair every state with text, a shape or an icon, as in "2 days old".
- Keep selected tabs and chips neutral, so the player rows hold the eye. A
  violet palette with solid tabs was tried and dropped for this.
- Mark lineup membership boldly: the green check and the "4/5" badge replaced
  grey marks and side bars that went unnoticed.
- Text has at least 4.5:1 contrast in both themes. The large unselected sport
  name may go to 3.2:1.

## Layout

- Design for the phone first: the key numbers sit beside the player's name and
  everything fits the screen's width.
- Keep phone rows to two lines, with the second value under the first. One-line
  rows hid ownership, floor and ceiling.
- Keep the space above the lineup small enough that a whole lineup fits on one
  phone screen.
- Below 1100 px, Lineup | Players sits beside the sports, and from 701 px the
  page is one centred column.
- From 1100 px, show the lineup on the left and the chart and player table on
  the right, with no tabs or phone-only choices.
- The player table names players in full, cut with an ellipsis only when a name
  doesn't fit. Its columns narrow with the space it has, not with the window.
- Put editing controls in the panel a tap opens, so rows stay compact.
- Keep legends in Slate details rather than under the tables.
- Touch targets are at least 44 px, or 40 px where space is tight.

## Shared images

- Share makes a picture of the lineup on screen in the dashboard's own dark look, whichever theme is on: styled
  cards were tried and found too much. Its only decoration is a glow behind the total and a bar behind each row, as
  long as its projection. `web/src/panel-look.ts` has one strength for each; 0 turns it off.
- NBA rows end with the player's ET tip-off, and the column heading says ET once.
- Its last line says when the projections were updated or fetched, as an exact ET time because an image is read later.
- Locked and Ignored are the user's own choices, not the panel's Out line, and only appear on Mine.
- A phone opens its share sheet, a desktop copies the image, and a download is the fallback. Closing the sheet
  says nothing. On a phone the button is dimmed until the image is ready, since a late sheet is refused.

## Messages and motion

- One card at the bottom holds changes, newer data and optimizer errors. The
  page always scrolls far enough to clear it.
- Loading, errors and old data share one design. An error says what happened and
  what to do next.
- Loading has the shape of the page that is coming, and nothing moves when the
  data or a solve arrives.
- With reduced motion, nothing animates or moves.
