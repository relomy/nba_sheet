# Issue tracker: GitHub

Issues and specs for this repo live as GitHub issues. Use the `gh` CLI for all operations.

## Conventions

- **Create an issue**: `gh issue create --title "..." --body "..."`.
- **Read an issue**: `gh issue view <number> --comments`.
- **List issues**: `gh issue list --state open` with appropriate filters.
- **Comment on an issue**: `gh issue comment <number> --body "..."`
- **Apply / remove labels**: `gh issue edit <number> --add-label "..."` / `--remove-label "..."`
- **Close**: `gh issue close <number> --comment "..."`

Infer the repo from `git remote -v`; `gh` does this automatically when run inside a clone.

## When `gh issue`/`gh pr` fail

Some cloud sessions fail `gh issue` and `gh pr` with a GraphQL 403. Use the REST equivalents via `gh api`:

- **View**: `gh api repos/{owner}/{repo}/issues/<n> --jq .body` and `gh api repos/{owner}/{repo}/issues/<n>/comments`
- **List**: `gh api "repos/{owner}/{repo}/issues?state=open&per_page=100"`
- **Create**: `gh api repos/{owner}/{repo}/issues -f title=... -f body=...`
- **Comment**: `gh api repos/{owner}/{repo}/issues/<n>/comments -f body=...`
- **Labels**: `gh api repos/{owner}/{repo}/issues/<n>/labels -f "labels[]=..."` / `gh api -X DELETE repos/{owner}/{repo}/issues/<n>/labels/<label>`
- **Close**: `gh api -X PATCH repos/{owner}/{repo}/issues/<n> -f state=closed`
- **Sub-issues and blockers**: `repos/{owner}/{repo}/issues/<n>/sub_issues`, `repos/{owner}/{repo}/issues/<n>/dependencies/blocked_by`
- **PR**: `gh api repos/{owner}/{repo}/pulls -f title=... -f head=... -f base=main -f body=...`

## Pull requests as a triage surface

**PRs as a request surface: no.**

When a skill says "publish to the issue tracker", create a GitHub issue. When it says "fetch the relevant ticket", run `gh issue view <number> --comments`.
