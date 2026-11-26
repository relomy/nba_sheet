# ETR diagnostics

Run the ETR authentication and parser checks without running the sheet updater:

```bash
uv run --locked python -m nba_sheet.cli.check_etr
```

The check uses the same configuration loader and projections URL as the updater.
It creates a temporary cookie file and does not change saved cookies, projection
files, update timestamps, Google Sheets, or notifications. Output contains only
the URL, authentication outcome, HTTP status, content type, projection row count,
usable player count, and parsed update timestamp. Usable players need a team,
recognized DraftKings position, positive salary, and finite positive points.
A failed login or no usable projections returns a
nonzero exit code. It does not print credentials or response HTML.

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

This uses the updater's persistent browser profile and lock. The output file may
contain authenticated page data. The updater itself does not write this HTML.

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
