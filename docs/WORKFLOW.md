# Workflow

Development procedures for commits, branches, pull requests, merges, and
handoffs.

## Commits

Use `type(scope): short summary`, with a lowercase `type` and an imperative
summary.

## Branches and pull requests

- Do not create merge commits. Rebase feature branches onto their integration
  branch and merge them with `git merge --ff-only`.
- Open one pull request per spec when the spec's work is complete.

## Handoff

State what changed (files and behavior), the commands run, what passed or
failed with exact failure summaries, and any follow-up risk.
