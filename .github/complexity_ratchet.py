#!/usr/bin/env python3
"""Touched-code complexity ratchet.

Compares Radon cyclomatic complexity for Python files changed between a base
revision (default: the merge-base of origin/main and HEAD) and a head
revision (default: HEAD). Fails when:

  - a function/method/class-method present only at head has complexity above
    10 (worse than Radon grade B), or
  - a block present at both revisions has higher complexity at head than at
    the base.

This is an additional, relative gate on top of the whole-codebase Radon
floor (`radon cc src -n D`) enforced separately in CI.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

NEW_BLOCK_MAX_COMPLEXITY = 10  # Radon grade B ceiling; anything higher is C or worse.


def run_git(args: list[str], cwd: Path | None = None) -> str:
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


def find_merge_base(base_ref: str, head_ref: str, cwd: Path | None = None) -> str:
    return run_git(["merge-base", base_ref, head_ref], cwd=cwd).strip()


def changed_python_files(base_sha: str, head_sha: str, cwd: Path | None = None) -> list[str]:
    output = run_git(
        ["diff", "--name-only", "--diff-filter=d", f"{base_sha}..{head_sha}", "--", "*.py"],
        cwd=cwd,
    )
    return [line.strip() for line in output.splitlines() if line.strip()]


def show_file_at_revision(sha: str, path: str, cwd: Path | None = None) -> str | None:
    """Return file content at `sha`, or None if the file didn't exist there."""
    result = subprocess.run(["git", "show", f"{sha}:{path}"], cwd=cwd, capture_output=True, text=True)
    if result.returncode != 0:
        return None
    return result.stdout


def materialize_revision(sha: str, paths: list[str], dest_dir: Path, cwd: Path | None = None) -> list[Path]:
    """Write each changed file's content at `sha` under dest_dir, preserving relative paths."""
    written: list[Path] = []
    for rel_path in paths:
        content = show_file_at_revision(sha, rel_path, cwd=cwd)
        if content is None:
            continue
        dest_path = dest_dir / rel_path
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        dest_path.write_text(content, encoding="utf-8")
        written.append(dest_path)
    return written


def run_radon_json(paths: list[Path]) -> dict[str, Any]:
    if not paths:
        return {}
    result = subprocess.run(
        ["radon", "cc", "--json", *[str(p) for p in paths]],
        capture_output=True,
        text=True,
    )
    if not result.stdout.strip():
        raise RuntimeError(f"radon cc --json produced no output: {result.stderr.strip()}")
    return json.loads(result.stdout)


def _flatten_block(
    block: dict[str, Any],
    module: str,
    class_name: str | None,
    results: dict[str, dict[str, Any]],
    parent_qual: str | None = None,
) -> None:
    name = block["name"]
    if parent_qual:
        qual = f"{parent_qual}.{name}"
    elif class_name:
        qual = f"{module}::{class_name}.{name}"
    else:
        qual = f"{module}::{name}"

    results[qual] = {"complexity": block["complexity"], "rank": block["rank"]}
    for closure in block.get("closures", []):
        _flatten_block(closure, module, class_name, results, parent_qual=qual)


def flatten_radon_json(radon_json: dict[str, Any], strip_prefix: Path | None = None) -> dict[str, dict[str, Any]]:
    """Flatten Radon's `cc --json` output into {qualified_name: {complexity, rank}}.

    Qualified names are `<module>::<name>` for functions, `<module>::<Class>.<name>`
    for methods, and dot-appended for nested closures. Class aggregate entries
    (type == "class") are skipped since their methods are already listed flatly.
    """
    results: dict[str, dict[str, Any]] = {}
    for path, blocks in radon_json.items():
        module = path
        if strip_prefix is not None:
            try:
                module = str(Path(path).relative_to(strip_prefix))
            except ValueError:
                module = path
        for block in blocks:
            if block["type"] == "class":
                continue
            _flatten_block(block, module, block.get("classname"), results)
    return results


def compare_blocks(
    base_blocks: dict[str, dict[str, Any]], head_blocks: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    """Compare flattened block maps and return violations.

    A violation occurs when a block new at head exceeds NEW_BLOCK_MAX_COMPLEXITY,
    or when a block present at both revisions is more complex at head than at base.
    """
    violations: list[dict[str, Any]] = []
    for qual, head_info in head_blocks.items():
        base_info = base_blocks.get(qual)
        if base_info is None:
            if head_info["complexity"] > NEW_BLOCK_MAX_COMPLEXITY:
                violations.append(
                    {
                        "qualified_name": qual,
                        "kind": "new_block_too_complex",
                        "head_complexity": head_info["complexity"],
                        "head_rank": head_info["rank"],
                    }
                )
        elif head_info["complexity"] > base_info["complexity"]:
            violations.append(
                {
                    "qualified_name": qual,
                    "kind": "complexity_regression",
                    "base_complexity": base_info["complexity"],
                    "base_rank": base_info["rank"],
                    "head_complexity": head_info["complexity"],
                    "head_rank": head_info["rank"],
                }
            )
    return violations


def check_touched_complexity(base_ref: str, head_ref: str, repo_dir: Path | None = None) -> list[dict[str, Any]]:
    repo_dir = repo_dir or Path.cwd()
    base_sha = run_git(["rev-parse", base_ref], cwd=repo_dir).strip()
    head_sha = run_git(["rev-parse", head_ref], cwd=repo_dir).strip()
    merge_base_sha = find_merge_base(base_sha, head_sha, cwd=repo_dir)

    changed = changed_python_files(merge_base_sha, head_sha, cwd=repo_dir)
    if not changed:
        return []

    with tempfile.TemporaryDirectory() as base_tmp, tempfile.TemporaryDirectory() as head_tmp:
        base_dir = Path(base_tmp)
        head_dir = Path(head_tmp)

        base_files = materialize_revision(merge_base_sha, changed, base_dir, cwd=repo_dir)
        head_files = materialize_revision(head_sha, changed, head_dir, cwd=repo_dir)

        base_blocks = flatten_radon_json(run_radon_json(base_files), strip_prefix=base_dir)
        head_blocks = flatten_radon_json(run_radon_json(head_files), strip_prefix=head_dir)

    return compare_blocks(base_blocks, head_blocks)


def format_violation(violation: dict[str, Any]) -> str:
    if violation["kind"] == "new_block_too_complex":
        return (
            f"NEW block too complex: {violation['qualified_name']} "
            f"complexity={violation['head_complexity']} grade={violation['head_rank']} "
            f"(must be grade B or better, i.e. complexity <= {NEW_BLOCK_MAX_COMPLEXITY})"
        )
    return (
        f"Complexity regression: {violation['qualified_name']} "
        f"{violation['base_complexity']} ({violation['base_rank']}) -> "
        f"{violation['head_complexity']} ({violation['head_rank']})"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fail when touched Python code regresses in Radon complexity.")
    parser.add_argument("--base", default="origin/main", help="Base revision (default: origin/main)")
    parser.add_argument("--head", default="HEAD", help="Head revision (default: HEAD)")
    parser.add_argument("--repo-dir", default=".", help="Repository directory (default: current directory)")
    args = parser.parse_args(argv)

    try:
        violations = check_touched_complexity(args.base, args.head, repo_dir=Path(args.repo_dir))
    except RuntimeError as exc:
        print(f"::error::complexity ratchet failed to run: {exc}", file=sys.stderr)
        return 1

    if not violations:
        print("Complexity ratchet: no violations found.")
        return 0

    print("Complexity ratchet violations:")
    for violation in violations:
        print(f"  - {format_violation(violation)}")
    print("::error::complexity ratchet found new-code or regression violations; simplify before merging")
    return 1


if __name__ == "__main__":
    sys.exit(main())
