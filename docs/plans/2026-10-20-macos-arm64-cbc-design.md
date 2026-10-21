# Native CBC on macOS arm64: issue #19 specification

## Problem Statement

On macOS arm64, lineup optimization fails before solving because PuLP 3.3.0 selects its bundled Intel CBC executable. Users encounter an operating-system architecture error instead of receiving optimized lineups. The reported environment uses Python 3.13 and has no external CBC on PATH.

The optimizer currently hardcodes bundled CBC for every platform. The original reproduction reported fourteen failing optimizer and lineup-pipeline tests. Skipping these tests does not provide a supported setup.

## Solution

Support native CBC on macOS arm64 through a documented external installation. Users install CBC with `brew install cbc` and ensure `cbc` is available on the application's PATH; optimization then selects it automatically.

If CBC is missing, stop optimization with an actionable installation error. If a discovered executable cannot run, surface the execution failure. Do not fall back to the bundled Intel executable. Preserve bundled CBC on other platforms and preserve existing lineup constraints and result contracts.

## User Stories

1. As a macOS arm64 user, I want a documented native CBC installation procedure, so that I can prepare a supported optimization environment.
2. As a macOS arm64 user, I want the optimizer to discover CBC on PATH automatically, so that I do not need additional application settings.
3. As a macOS arm64 user, I want an actual lineup solve to succeed after installation, so that I can use the optimizer for my slate.
4. As a macOS arm64 user with CBC missing, I want an error explaining the prerequisite and installation command, so that I can repair my environment.
5. As a macOS arm64 user with an unusable CBC executable, I want the execution failure to remain visible, so that I can diagnose the installation.
6. As a macOS arm64 user, I want optimization to avoid the incompatible bundled Intel fallback, so that the original architecture failure does not recur silently.
7. As a user on another supported platform, I want bundled CBC to remain the default, so that my existing setup continues to work.
8. As a lineup user, I want required and ignored players, salaries, positions, and the selected scoring metric to retain their existing behavior, so that the environment fix does not change lineup rules.
9. As a Top-N lineup user, I want lineup counts, diversity constraints, and partial-result behavior to remain intact, so that I can continue comparing alternatives.
10. As a lineup user with an infeasible slate, I want the existing no-result behavior to remain distinct from a broken solver installation, so that I can distinguish input constraints from environment problems.
11. As a user of ETR, averaged projections, or FLabs, I want the same platform selection policy to apply, so that compatibility does not depend on the projection pipeline.
12. As a maintainer, I want automated coverage for platform selection and missing prerequisites through the existing optimizer API, so that platform regressions are detected.
13. As a maintainer, I want native macOS arm64 CI to perform real CBC solves, so that executable discovery alone is not mistaken for compatibility.
14. As a maintainer, I want Linux CI to retain real bundled-CBC coverage, so that the existing platform behavior remains verified.
15. As a contributor, I want the complete test suite to run without solver-related skips, so that a green build represents a working optimizer.

## Implementation Decisions

- Keep CBC and the currently locked PuLP 3.3.0 dependency. No dependency upgrade or new optimization engine is required.
- Centralize platform-specific selection in the existing optimizer implementation, shared by all lineup pipelines.
- Identify macOS arm64 using the operating system and architecture reported by the running Python process.
- On macOS arm64, use PuLP's external-CBC interface, `COIN_CMD`, to execute `cbc` discovered through PATH.
- On other platforms, retain `PULP_CBC_CMD` and its bundled executable.
- Keep solver output disabled as it is today.
- Do not add a solver-selection setting or explicit executable-path setting.
- When external CBC is missing on macOS arm64, raise a clear error identifying the native prerequisite, `brew install cbc`, and the PATH requirement before attempting an incompatible bundled solve.
- A discovered executable is not proof of compatibility. Preserve execution errors if it cannot run; never silently switch to bundled CBC on macOS arm64.
- Preserve existing optimizer return values for infeasible or nonoptimal models and existing exception propagation for execution failures.
- Update existing setup documentation with installation and verification instructions.
- Provision native CBC in macOS CI and verify the job runs as arm64. Retain the existing Linux job.
- Preserve public optimizer interfaces, lineup constraints, projection handling, and output schemas.

## Testing Decisions

- Confirmed with the user: use the existing optimizer API as the primary testing seam, supported by existing lineup-pipeline integration tests and real CBC solves. Do not introduce a public solver framework solely for testing.
- Good tests assert observable lineup results, actionable errors, and the executable-selection policy at the external solver boundary. They should not couple to private helper structure.
- Exercise macOS arm64 with CBC available and absent; verify missing CBC produces installation guidance and does not attempt bundled CBC.
- Exercise a discovered but unusable executable; verify its failure is surfaced rather than converted into an infeasible or empty result.
- Cover representative non-arm64-macOS platform cases to verify bundled CBC remains selected even when an external CBC is available.
- Use controlled platform and executable discovery in focused policy tests. Keep real solver execution in integration coverage.
- Build on existing optimizer tests for valid lineups, required and ignored players, infeasibility, salary parsing, alternate metrics, and Top-N count, diversity, and partial results.
- Retain existing lineup-pipeline coverage for lineup deltas, canonical ETR Top-N results, and averaged projections; ensure the centralized policy also serves FLabs.
- On native macOS arm64, verify an actual lineup solve and run the complete optimizer and lineup-pipeline suites, followed by the full test suite without solver-related skips.
- Run the complete suite on Linux using bundled CBC.
- Before implementation completion, run dependency synchronization, pytest, Ruff format checking, Ruff lint, and ty checking with the repository's quality dependencies installed. Run the CI complexity gates as applicable.
- Report exact failing commands and environment blockers; do not treat executable discovery or mocked solves as sufficient evidence of native compatibility.

## Out of Scope

- Supporting alternative optimization engines or general solver configuration.
- Custom CBC path settings; users can expose their installation through PATH.
- Upgrading PuLP, changing the lockfile's dependency versions, or changing Python support.
- Standardizing external CBC across every platform.
- Bundling a native CBC binary or installing Homebrew/CBC automatically from application code.
- Rosetta-specific architecture detection or compatibility management.
- Changes to dfs-common or any other repository.
- Changes to lineup objectives, constraints, ranking, schemas, or business behavior.
- Changing CLI exit-code handling, restructuring pipeline side effects, or performing a broader documentation cleanup.

## Further Notes

The current project configuration and CI require Python 3.13; the Python 3.11 statement in AGENTS.md is stale. Use the actual project configuration for implementation and verification.

The CLI currently logs propagated exceptions without setting a nonzero exit code. This spec requires optimization to stop and the error to remain visible; it does not promise a changed process exit status or rollback of projection writes that occurred earlier.

Use version-specific PuLP documentation: newer PuLP releases describe different CBC packaging and interfaces.

- [PuLP 3.3.0 CBC implementation](https://github.com/coin-or/pulp/blob/3.3.0/pulp/apis/coin_api.py)
- [Homebrew CBC formula](https://formulae.brew.sh/formula/cbc)
- [GitHub-hosted runner reference](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)

This scoped, reversible integration change does not require an ADR and introduces no new project-specific glossary terms.
