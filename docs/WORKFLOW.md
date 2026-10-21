# Delivery Workflow

## Verification

Run the relevant completion checks in `docs/TESTING.md` before reporting a
change complete. Report every command run and every failure with its exact
command and a concise summary.

Enable the repository hook once per clone with:

```bash
git config core.hooksPath .githooks
```

Commits then run the local quality gates automatically. CI remains a backstop
for clones where hooks are not enabled.

## Commit messages

Use the format `type(scope): short summary`.

- Keep `type` lowercase (`feat`, `fix`, `test`, `docs`, `chore`, etc.).
- Make the summary imperative and concise.

## Handoff

In the final response, state:

- what changed, including files and behavior;
- what commands were run and whether they passed;
- any remaining risk or follow-up.
