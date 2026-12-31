# ETR diagnostics

Run the ETR authentication and parser checks without running the sheet updater:

```bash
uv run --locked python -m nba_sheet.cli.check_etr
```

The check uses the same configuration loader and projections URL as the updater.
By default it does not sign in: it tries the updater's saved session
(`cookies_etr.pkl`) on a temporary copy, so the updater's file is never changed or
deleted. ETR appears to keep one active session per account (not proven), so a
fresh sign-in can log the updater out. The check does not change projection files,
update timestamps, Google Sheets, or notifications. Output contains only the URL,
authentication outcome, HTTP status, content type, projection row count, usable
player count, parsed update timestamp and the fields below. Usable players need a
team, recognized DraftKings position, positive salary, and finite positive points.
No accepted session or no usable projections returns a nonzero exit code. It does
not print credentials, cookies or response HTML.

Without an accepted saved session, nothing is submitted and no sign-in is counted.
`error` is then `no_usable_saved_session` (the file is missing, expired or
unreadable) or `saved_session_rejected` (ETR did not accept it). A Cloudflare
challenge or a block is reported as `category` instead, without either value.

To sign in on purpose:

```bash
uv run --locked python -m nba_sheet.cli.check_etr --sign-in
```

This submits the credentials once, counted toward the daily limit, even if the
saved session still works. It may end other ETR sessions on the account. On
success it replaces the updater's cookie file, so the updater continues on the new
login, and reports `session_saved: true` (`false`, with a nonzero exit code, when
the file could not be written). A failed sign-in leaves the file as it was.
`--sign-in` cannot be combined with `--chromium` or `--rendered-html`.

Configuration normally comes from the repository's `config.json`, with top-level
`etr_username` and `etr_password` fields. `NBA_SHEET_CONFIG_FILE` can select a
different file; `ETR_USERNAME` and `ETR_PASSWORD` override credentials. The CLI
also loads `.env`.

On October 20, 2026, an unauthenticated GET of ETR's WordPress login page returned
a Cloudflare cache hit without the required `wordpress_test_cookie`. Requesting
the page with standard `Cache-Control: no-cache` and `Pragma: no-cache` headers
returned a dynamic response that set the cookie. The session now performs this
initial request before submitting the login form. Cookie initialization and
credential acceptance are separate checks: a working preflight does not establish
that the login succeeded or that projections can be parsed.

The requests path (`EtrService`) uses a Chrome-impersonating HTTP client
(`curl_cffi`, `impersonate="chrome"`) rather than `python-requests`. Cloudflare
fingerprints python-requests' TLS and HTTP behavior and answers it with a 403
`cf-mitigated: challenge`, even with a Chrome User-Agent. The impersonating client
passes without a `cf_clearance` cookie, so none is stored or needed. The cookie
file keeps its format and 14-day expiry; a file written by the older requests
client still loads, and an unreadable or incompatible one is discarded with a
warning, costing one login. The `--chromium` probe below still uses python-requests
with the browser's cookies.

Compare effective configuration settings when another host works, including
environment overrides and the selected configuration file. Do not publish
credentials or password hashes in logs.

To check an existing Chromium sign-in on the Pi under the cron account, run:

```bash
uv run --locked --with yt-dlp python -m nba_sheet.cli.check_etr --chromium
```

Pass `--profile` with the Chromium profile used by DK Results when it uses a
profile override. This check sends only the WordPress login cookies scoped to
ETR. It reports the projection HTTP status and usable row count and stops if
the server returns a challenge. It leaves the updater session cache untouched.

To inspect the page rendered by the updater's Playwright Chromium fallback, request
an HTML capture explicitly:

```bash
uv run --locked python -m nba_sheet.cli.check_etr --rendered-html /path/to/etr-debug.html
```

This uses the updater's persistent browser profile and lock. It signs in (counted)
when that profile has no working session, even without `--sign-in`. The output file may
contain authenticated page data. The updater itself does not write this HTML.

## Failure fields and the ETR cooldown

When a check fails, its JSON output can include these fields:

- `category`: why the fetch failed, from the same classifier the updater logs:
  `account_blocked` (ETR's "unusually high activity" page), `rate_limited` (HTTP 429), `locked_out` ("you are
  temporarily locked out"), `sign_in_capped` (the daily sign-in limit), `cloudflare_challenge`,
  `response_uninspectable`, `sign_in_required`, `unusable_projections`, or `error` for an exception that
  fits none of these.
- `exception_class` and `exception_message`: set when an exception was raised.
  The message is cut to 200 characters and has the ETR username and password
  removed.
- `cooldown`: present only while a failure cooldown stops the updater from
  calling ETR, as `{"active": true, "category": ..., "until": ...}`. `category`
  is the failure that started it and `until` is the UTC time the updater may
  contact ETR again. It is logged as a warning.
- `fetch_interval`: present when the minimum fetch interval since the last
  attempt has not yet passed, as `{"elapsed": false, "until": ...}`. This is a
  normal schedule state, not a failure: it is logged at INFO, not as a cooldown.
  The interval is 5 min from 60 min before first tip until last tip and 15 min
  otherwise; first and last tip come from the schedule cache or the NBA schedule
  service, so `check_etr` may read the schedule (never ETR) to give the same
  answer as the updater. When the schedule lookup fails, NBA polling waits until
  11:30 a.m. Eastern, then uses the 15 min interval and 30 min cap for NBA
  cooldowns.
- `nba_schedule`: `{"skipped": true, "until": ...}` when the updater is waiting
  for the NBA release or the schedule fallback. On a confirmed day with no NBA
  games `until` is null. The release is Eastern noon or 30 min before the first
  tip, whichever comes first. If a cooldown or minimum fetch interval extends
  the wait beyond release, `until` gives the effective resume time and
  `release` gives the NBA release time. This decision is logged at INFO.
- `after_last_tip`: `true` when every game today has tipped off, so the updater
  skips ETR until the next day. Logged at INFO; there is no `until`.
  In the 15 min before first tip, the updater makes one attempt per slate that
  overrides the minimum interval and cooldowns for failures other than
  `account_blocked`, `rate_limited`, `locked_out`, and `response_uninspectable`.
  `check_etr` reports that decision, so none of these keys appears while the
  override is still unused; it never uses the override up (the updater's marker
  is `pre_tip_attempt_slate` in the state file).

The cooldown is shared (amends #187 story 12): a failed requests login starts or
extends it with `category` `requests_login_failed`, even if the browser fallback
then supplies projections (a failed NFL login does too, without touching the
pre-tip attempt), and while it is active the updater skips every ETR
call, the browser fallback included. Only a usable requests-path fetch clears
it. NFL Main checks the shared failure hold even when an NBA schedule reason
takes precedence in the log. An NFL 429, lockout or account block starts the
shared hold at that attempt. NBA release time and previous NBA attempt timing
cannot shorten that hold. Updater runs share a lock around admission, ETR requests,
and cooldown outcomes.

`account_blocked` and `locked_out` go straight to the cap in force (4 h, or
30 min in the slate window); `rate_limited` backs off like other failures. A
later block never shortens a longer block hold.

Sign-in attempts are also limited per day (`docs/outputs.md`,
`etr_sign_ins.json`), and `check_etr --sign-in` uses the NBA share. The default
mode submits no credentials.

An active cooldown also logs a warning with the same category
and time. When none is active, or the state file is missing or unreadable, the keys are
absent. The updater and `check_etr` share one decision function, so they
cannot disagree about whether a block is active.

`check_etr` reads the cooldown state file (default `etr_cooldown.json`
beside the other state files; `NBA_SHEET_ETR_COOLDOWN_FILE` overrides it), with
one exception: a block, lockout or 429 the check sees is recorded as a cooldown.
While such a hold is active every mode reports it and exits 1 without contacting
ETR. Other cooldowns do not stop the check, and other failures record nothing.

Every probe counts as ETR activity. Each mode contacts ETR (a session check, a
sign-in, a projections request, or a browser session), and ETR can count these against the
account just as it counts updater traffic. While a cooldown is active, and
especially after `account_blocked`, `locked_out` or `rate_limited`, do not run `check_etr` repeatedly; wait for
the `until` time.

The rendered browser pauses ETR responses before Chromium renders them or
follows redirects. Known blocks and HTTP 429 stop the browser session. An
explicitly empty redirect can proceed. Chromium exposes redirect headers but neither the response body nor a body
stream, so lengthless or nonempty redirects stop with
`response_uninspectable` before following Location. This outcome uses the
full cooldown cap as a precaution, including when the redirect ultimately
would have been empty. Requests already sent before
Chromium received a terminal response may still reach the server.

To reset the cooldown after ETR lifts the account flag, delete the state file.
The next updater run then behaves as if there were no history and does a full
fetch.

The authenticated page also changed its embedded projection data from a
backtick-delimited `JSON.parse` argument to an escaped, double-quoted JSON string.
The parser supports both forms by decoding the outer JSON string when present,
then decoding its payload. It does not execute JavaScript. After this change, the
live diagnostic returned 85 DraftKings MAIN/default players, with numeric salary,
points, ceiling, and ownership plus populated position/team fields. The bare URL
and `?site=DK` contained identical embedded data; existing DraftKings filtering
remains authoritative.

That payload contained no minutes field for any site. Existing sheet and lineup
code represents absent minutes as zero, and historical minutes comparisons can
therefore show a drop. The points-based optimizer does not require minutes. No
minutes values are inferred by the parser.

The focused regression checks are:

```bash
uv run --locked pytest tests/test_etr_service.py tests/test_check_etr.py tests/test_etr_parser.py
```

## Discord alerts

The updater posts to the lineup webhook (the same one as lineup notifications)
when ETR is unavailable near the slate. Alerts are sent only from 60 min before
first tip until last tip, and only by the updater: `check_etr` never sends one.
The text gives a plain-wording reason and the time ETR will next be tried in US
Eastern (for example `5:40 PM ET`), or `on the next run` or `none today`. It
never includes credentials, cookies, webhook URLs or page bodies.

| Category in the log and state file | Wording in the alert |
| --- | --- |
| `account_blocked` | ETR blocked the account for unusually high activity |
| `rate_limited` | ETR rate limited the request (HTTP 429) |
| `locked_out` | ETR temporarily locked the account out |
| `sign_in_capped` | the daily ETR sign-in limit is reached |
| `cloudflare_challenge` | Cloudflare challenged the request |
| `sign_in_required` | ETR sign-in is required |
| `unusable_projections` | ETR returned no usable projections |
| `requests_login_failed` | ETR login failed |
| anything else (for example `error`) | ETR failed with an unexpected error |

- `ETR is failing: <reason>. Projections are stale. Next ETR attempt: <time>.`
  (`ETR is blocked: ETR blocked the account for unusually high activity. ...`
  for the block page). Sent once per
  episode, an episode being the failures since the last usable fetch. An episode
  that began before the window alerts on the first run after the window opens.
- `ETR is stale going into lock: the pre-tip attempt failed (<reason>). Next ETR attempt: <time>.`
  Sent once per slate when the pre-tip attempt fails.
- `ETR has recovered: usable projections were fetched.` Sent only if a failure
  alert was sent for that episode. A recovery outside the window clears the
  marker without a message. A run whose projections came from the browser
  fallback also counts as a recovery, although the requests login still fails
  and the cooldown stays active. The state file's `browser_delivered` records
  it, so no failing or stale alert is sent in that run or in the cooldown-skipped
  runs after it, until the next failure or requests success.

The state file holds the markers `alerted`, `stale_alerted_slate` and `failing_alerted_slate`; a missing
or invalid value means "not alerted". A failed send is logged and never affects
the run or ETR timing. It leaves the marker unset, so the next run inside the
window tries again.

The Lineup check (`docs/lineup-check.md`) reads `stale_alerted_slate`: once the
stale alert has gone out for a slate, it sends no "projections may be out of date"
message for it.

## NFL Main output

Create a worksheet named `ETR NFL Projections` in the spreadsheet used by the
NBA pipeline before enabling this change. NFL Main writes the dataset's UTC
update time to `A1:B1` and the DraftKings projections from `A3` down.
NFL runs serialize that sheet update and skip datasets older than or equal to
the timestamp already on the tab. The updater also reads legacy EST and EDT
timestamps from the previous NFL output.
