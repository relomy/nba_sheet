# Dashboard design rules

Colour values are the tokens in [`web/src/base.css`](web/src/base.css). Check
every change against the widths and screenshots in
[`docs/TESTING.md`](docs/TESTING.md#ui-changes).

## Colour

- Colour marks position, state and the accent: brand, focus, the primary action
  and the sorted column. Numbers stay in the text colours.
- Positions have their own `--pos-*` tokens, apart from the accent and status
  colours. NBA and NFL use them, so check both pages.
- Pair every state with text, a shape or an icon, as in "Stale · 2d old".
- Keep selected tabs and chips neutral, so the player rows hold the eye. A
  violet palette with solid tabs was tried and dropped for this.
- Mark lineup membership boldly: the green check and the "4/5" badge replaced
  grey marks and side bars that went unnoticed.

## Layout

- Design for the phone first: the key numbers sit beside the player's name and
  everything fits the screen's width.
- Keep phone rows to two lines, with the second value under the first. One-line
  rows hid ownership, floor and ceiling.
- Put editing controls in the panel a tap opens, so rows stay compact.
- Keep the space above the lineup small enough that a whole lineup fits on one
  phone screen.
- Head every page the same way: the sports, then the line naming what is on
  screen. Below 1100 px, Lineup | Players sits beside them.
- From 1100 px, show the lineup on the left and the chart and player table on
  the right, with no tabs or phone-only choices. Between phone and that width,
  keep the phone layout in a centred column.
- Keep legends in Slate details rather than under the tables.
- Keep Built-in | Mine visible even before a lineup is built; users could not
  find Mine when it was hidden.
