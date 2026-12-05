#!/bin/sh
# Token budget check: no committed file may exceed the token budget.
#
# Usage: check-token-budget.sh              check the staged files (pre-commit)
#        check-token-budget.sh PATH...      check these repo-root-relative paths
#        check-token-budget.sh --base REF   check the files changed in REF...HEAD,
#                                           sized from the index (CI and the
#                                           software factory, where it matches HEAD)
#
# Tokens = bytes / 4 (rounded up) of the staged blob; the budget is 5000 tokens
# for every file. Skipped: deleted files, `linguist-generated` files and
# binaries. Needs only POSIX sh and git.
set -u

LIMIT=5000
DOCS="docs/TESTING.md#token-budget"
SPLIT_DOCS="docs/TESTING.md#splitting-an-over-budget-python-file"

# Value of git attribute $1 for path $2, read from the index.
attr() {
  git check-attr --cached "$1" -- "$2" | sed "s/^.*: $1: //"
}

recipe() {
  case $1 in
    test_*.py | */test_*.py | *_test.py | conftest.py | */conftest.py | tests/*_helpers.py)
      echo "  Python test: split it into sibling files tests/test_<area>_<focus>.py,"
      echo "  with shared helpers and fakes in tests/<area>_helpers.py."
      echo "  See $SPLIT_DOCS"
      ;;
    *.py)
      echo "  Python module: move cohesive parts into sibling modules and keep this"
      echo "  module as the public surface that re-exports the moved public names."
      echo "  See $SPLIT_DOCS"
      ;;
    *.md)
      echo "  Markdown: split by H2 into linked pages, or move content that is not"
      echo "  this doc's job to the doc that owns it. Keep sections that tools read."
      ;;
    *)
      echo "  Split it into smaller files along its natural sections."
      ;;
  esac
}

script=$(cd "$(dirname "$0")" && pwd)/$(basename "$0")
cd "$(git rev-parse --show-toplevel)" || exit 2

if [ "$#" -eq 0 ]; then
  # Re-run on the NUL-delimited staged set; the --paths marker stops recursion
  # when xargs runs us with no paths.
  git diff --cached --name-only -z --diff-filter=ACMR |
    xargs -0 sh "$script" --paths || exit 1
  exit 0
fi
if [ "$1" = "--base" ]; then
  # Dry-run the diff first: a failing `git diff` in the pipe below would hand
  # xargs no paths, and the check would pass without checking anything.
  if [ "$#" -ne 2 ] || ! git diff --name-only "$2"...HEAD >/dev/null 2>&1; then
    echo "Token budget: --base needs one ref that shares history with HEAD (got: ${2-nothing})." >&2
    exit 2
  fi
  git diff -z --name-only --diff-filter=ACMR "$2"...HEAD |
    xargs -0 sh "$script" --paths || exit 1
  exit 0
fi
[ "$1" = "--paths" ] && shift

empty_tree=$(git hash-object -t tree /dev/null)
failed=0
for path in "$@"; do
  case $(attr linguist-generated "$path") in set | true) continue ;; esac
  bytes=$(git cat-file -s ":$path" 2>/dev/null) || continue
  [ "$bytes" -gt $((LIMIT * 4)) ] || continue
  # git's binary detection on the staged blob: numstat prints "-" for binaries.
  case $(git diff --cached --numstat "$empty_tree" -- "$path") in -*) continue ;; esac
  tokens=$(((bytes + 3) / 4))
  echo "$path: $tokens tokens, budget $LIMIT, over by $((tokens - LIMIT))" >&2
  recipe "$path" >&2
  failed=1
done
if [ "$failed" -ne 0 ]; then
  echo "Token budget exceeded (tokens = bytes / 4)." >&2
  echo "See $DOCS" >&2
fi
exit "$failed"
