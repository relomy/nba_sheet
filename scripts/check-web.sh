#!/bin/sh
# Typecheck the web app once per commit, only when a staged file can affect it.
# Runs the type-check half of CI's `npm run build` (`tsc -b`; tsconfig.json sets
# noEmit). Needs no network; needs `npm ci` to have been run.
set -eu

repo_root=$(git rev-parse --show-toplevel)
cd "$repo_root"

# --no-renames lists a rename as delete + add, so moving a file out of web/ counts.
if ! git diff --cached --name-only --no-renames --diff-filter=ACMD |
  grep -Eq '^(web/|package\.json$|package-lock\.json$|tsconfig\.json$|vite\.config\.ts$|vitest\.config\.ts$)'; then
  exit 0
fi

if [ ! -x node_modules/.bin/tsc ]; then
  echo "web/ files are staged but node_modules is missing: run 'npm ci' in the repo root." >&2
  exit 2
fi

echo "+ tsc -b"
exec node_modules/.bin/tsc -b
