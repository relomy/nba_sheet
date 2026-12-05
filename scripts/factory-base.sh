#!/bin/sh
# Print the commit a software factory run started from, for .factory.json checks.
#
# The factory runs checks in a repo with no remote, so origin/main does not
# resolve there. It marks the run's starting commit with one branch named
# factory/<task>-baseline. Fails unless exactly one such branch exists.
set -eu

refs=$(git for-each-ref --format='%(refname)' 'refs/heads/factory/' |
  grep -E '^refs/heads/factory/[^/]+-baseline$' || true)
count=$(printf '%s' "$refs" | grep -c . || true)
if [ "$count" -ne 1 ]; then
  echo "factory-base: expected one factory/<task>-baseline branch, found $count" >&2
  exit 2
fi
git rev-parse --verify "$refs^{commit}"
