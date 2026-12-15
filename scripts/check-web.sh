#!/bin/sh
# Typecheck the web app once per commit, only when a staged file can affect it.
# Mirrors CI's `tsc -b` step in node-checks.yml (tsconfig.json includes web/src and
# the vite/vitest configs). Needs no network; needs `npm ci` to have been run.
set -eu

repo_root=$(git rev-parse --show-toplevel)
cd "$repo_root"

if ! git diff --cached --name-only --diff-filter=ACMRD |
  grep -Eq '^(web/|package\.json$|package-lock\.json$|tsconfig\.json$|vite\.config\.ts$|vitest\.config\.ts$)'; then
  exit 0
fi

if [ ! -x node_modules/.bin/tsc ]; then
  echo "web/ files are staged but node_modules is missing: run 'npm ci' in the repo root." >&2
  exit 2
fi

echo "+ tsc -p tsconfig.json --noEmit"
exec node_modules/.bin/tsc -p tsconfig.json --noEmit
