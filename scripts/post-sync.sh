#!/usr/bin/env bash
# Post-sync hook: run after every `uv sync` on the deploy host.
# `uv sync` upgrades the playwright package but not its bundled Chromium; ETR's
# browser login then fails with "Executable doesn't exist". This installs the
# browser the locked playwright version expects.
# Idempotent: takes seconds when the browser is already current.
# The Pi's ~/Desktop/sync_repos.sh calls this if it is present and executable.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
uv run playwright install chromium
