# Code Conventions

## Boundaries

- Keep edits in this repository.
- Ask before changing public outputs or integrations.
- Ask before changing `../dfs_common` or another repository.

## Repository-specific guidance

- Run project commands through `uv`.
- Keep root entrypoint scripts thin and put application logic under
  `src/nba_sheet/`.
- Keep tests focused on public behavior and preserve exact notification,
  spreadsheet, and logging outputs where they are part of the contract.
- Use the repository terminology documented in `GLOSSARY.md` when it exists.

## File size

There is currently no repository-wide file-size gate. The versioned
`.githooks/pre-commit` hook runs the quality checks documented in
`docs/TESTING.md`. When a module or test file becomes difficult to navigate,
split it along a real seam: keep the public interface stable, move cohesive
behavior into focused modules, and preserve the existing tests. Update the
relevant documentation when a split changes the module map.

## Generated and local files

Do not commit secrets, local credentials, cookies, caches, downloaded data, or
runtime logs. Keep generated files tracked only when they are intentional
project artifacts and their regeneration process is documented.
