# Coding Standards

Read during review. Tooling-enforced rules live in `pyproject.toml` and the
quality commands documented in `docs/TESTING.md`.

## Module layout

Keep related modules together under `src/nba_sheet/`. Package `__init__.py`
files should export the public names callers are expected to use. Keep the
root scripts (`main.py` and `the_scheduler.py`) thin; application logic
belongs under `src/nba_sheet/`.

## Compose collaborators

A class with several jobs should own one collaborator per job, built or passed
in through `__init__`. Stateless parsing, formatting, and transformation logic
should be module-level functions. Use dataclasses for values and configuration.

## Inject time and I/O

Keep HTTP, filesystem, Google Sheets, Discord, and other side-effecting
dependencies behind injectable collaborators or narrow protocols. Tests should
pass fakes rather than patching module globals when a seam is practical.

## Tests

Tests should drive public interfaces and mirror the source area they cover.
Prefer focused test modules over a single growing test file. Shared fakes and
builders belong in `conftest.py` or a clearly named test helper module.

Assert exact externally meaningful outputs: notification text, stored values,
sheet rows, and important log messages. A truthiness check such as
`assert sender.messages` is weaker than asserting the expected messages.

## Change scope

Make the smallest safe change that solves the request. Prefer existing seams
and abstractions before adding new ones. Keep unrelated refactors in separate
changes, and ask before changing downstream outputs or integrations.

## Domain vocabulary

Use the terms defined in `GLOSSARY.md` when it exists. If a change contradicts
an ADR, call that out explicitly rather than silently overriding the decision.
