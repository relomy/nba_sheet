# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0](https://github.com/relomy/nba_sheet/compare/nba_sheet-v0.0.1...nba_sheet-v0.1.0) (2026-04-06)

### Added
- Add top-n lineup optimization with diversity constraints and Discord notification output.
- Add configurable top lineup settings, delta-threshold notifications, and debug-banner sends.
- Add ETR top-n exposure analysis and sheet rendering support.
- Add optional FLabs integration, including a disabled mode and metadata-aware projection handling.
- Add tipoff schedule enrichment and started-player locking support in lineup flows.
- Add shared NBA sheet repository/service helpers and sheet-domain utilities.
- Add pipeline notifications for constraint changes and ignored-player updates.

### Changed
- Migrate the project to a `src/` package layout with Python 3.11 + `uv` tooling.
- Refactor orchestration into pipeline/service modules with tighter typed contracts.
- Improve Discord lineup rendering with compact formatting and better table alignment.
- Standardize projection-provider normalization and lineup comparison boundaries.
- Delegate Google Sheets and Discord wrappers to shared `dfs-common` infrastructure.
- Reduce noisy logging while improving optimizer/top-n progress visibility.

### Fixed
- Fix phantom lineup diffs after unsent notification runs.
- Fix top-n snapshot persistence ordering to avoid duplicate or stale alerts.
- Fix lineup output finalization to avoid mutating source lineup data.
- Fix near-zero lineup deltas so they are treated as unchanged in debug decisions.
- Fix FLabs metadata timestamp parsing and missing-timestamp fallback handling.
- Fix CI behavior for private `dfs-common` checkout, lint scope, and workflow setup.
- Fix suffix/name-matching and schedule edge cases in notification output.
