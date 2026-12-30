# Coding Standards

Read during review. Tooling-enforced rules live in `pyproject.toml` and the
quality commands documented in `docs/TESTING.md`.

## Module layout

Keep related modules together under `src/nba_sheet/`. Package `__init__.py`
files should export the public names callers are expected to use. Keep the
root scripts (`main.py` and `the_scheduler.py`) thin; application logic
belongs under `src/nba_sheet/`. When a module grows hard to navigate, split it
along a real seam, keeping its public interface and tests stable.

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

Web tests (`web/`) must survive a restyle or a reworded label:

- Assert behaviour, state and data, and find elements by role and accessible
  name.
- Match exact copy only when the words carry the meaning: a warning, a failure's
  reason, a state. Then match that sentence, not the text joined around it.
- Don't assert class names, colours, sizes or DOM nesting. Where a style is the
  behaviour (a control that must be hidden), assert its effect, such as the
  computed visibility.

## Surface failures

A failed side effect raises, or returns a result its caller must handle. Flag
every **swallowed failure**: an `except` around I/O that logs and carries on as
if the call succeeded. Logging and continuing is fine for best-effort work
(cache reads, optional fallbacks) whose failure nothing downstream relies on.

## Explicit data flow

Each pipeline step receives the data it needs as arguments and hands results
on as return values. Flag **temporal coupling**: a step reading a file or
module global that an earlier step of the same run wrote.

## Backward-compatible state

Persisted state whose loss changes behaviour (notification state, sent-message
records) keeps loading in its previous shape after a format change. Flag a
changed stored key or shape that ships without a test loading the old shape.

## Domain vocabulary

Domain vocabulary and ADRs: see `docs/agents/domain.md`.
