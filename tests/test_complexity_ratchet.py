"""Tests for the touched-code complexity ratchet (.github/complexity_ratchet.py)."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

_MODULE_PATH = Path(__file__).resolve().parents[1] / ".github" / "complexity_ratchet.py"
_spec = importlib.util.spec_from_file_location("complexity_ratchet", _MODULE_PATH)
assert _spec is not None and _spec.loader is not None
complexity_ratchet = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = complexity_ratchet
_spec.loader.exec_module(complexity_ratchet)

compare_blocks = complexity_ratchet.compare_blocks
flatten_radon_json = complexity_ratchet.flatten_radon_json
check_touched_complexity = complexity_ratchet.check_touched_complexity
NEW_BLOCK_MAX_COMPLEXITY = complexity_ratchet.NEW_BLOCK_MAX_COMPLEXITY


def _block(complexity: int, rank: str = "A") -> dict:
    return {"complexity": complexity, "rank": rank}


class TestCompareBlocks:
    def test_new_block_above_grade_b_fails(self):
        base = {}
        head = {"mod.py::messy": _block(15, "D")}

        violations = compare_blocks(base, head)

        assert len(violations) == 1
        assert violations[0]["kind"] == "new_block_too_complex"
        assert violations[0]["qualified_name"] == "mod.py::messy"

    def test_new_block_at_or_below_grade_b_passes(self):
        base = {}
        head = {"mod.py::fine": _block(NEW_BLOCK_MAX_COMPLEXITY, "B")}

        violations = compare_blocks(base, head)

        assert violations == []

    def test_existing_block_increased_complexity_fails(self):
        base = {"mod.py::fn": _block(5, "A")}
        head = {"mod.py::fn": _block(8, "B")}

        violations = compare_blocks(base, head)

        assert len(violations) == 1
        assert violations[0]["kind"] == "complexity_regression"
        assert violations[0]["base_complexity"] == 5
        assert violations[0]["head_complexity"] == 8

    def test_existing_block_improved_complexity_passes(self):
        base = {"mod.py::fn": _block(12, "C")}
        head = {"mod.py::fn": _block(6, "B")}

        violations = compare_blocks(base, head)

        assert violations == []

    def test_unchanged_complexity_passes(self):
        base = {"mod.py::fn": _block(7, "B")}
        head = {"mod.py::fn": _block(7, "B")}

        violations = compare_blocks(base, head)

        assert violations == []

    def test_same_letter_grade_different_complexity_is_a_regression(self):
        # C11 -> C15: both grade C, but complexity increased.
        base = {"mod.py::fn": _block(11, "C")}
        head = {"mod.py::fn": _block(15, "C")}

        violations = compare_blocks(base, head)

        assert len(violations) == 1
        assert violations[0]["kind"] == "complexity_regression"

    def test_no_changes_produces_no_violations(self):
        assert compare_blocks({}, {}) == []


class TestFlattenRadonJson:
    def test_flattens_functions_methods_and_nested_closures_by_qualified_name(self):
        radon_json = {
            "pkg/mod.py": [
                {"type": "function", "name": "top_level", "complexity": 3, "rank": "A", "closures": []},
                {
                    "type": "function",
                    "name": "outer",
                    "complexity": 4,
                    "rank": "A",
                    "closures": [
                        {"type": "function", "name": "inner", "complexity": 2, "rank": "A", "closures": []},
                    ],
                },
                {
                    "type": "method",
                    "name": "do_thing",
                    "classname": "Widget",
                    "complexity": 5,
                    "rank": "A",
                    "closures": [],
                },
                {
                    "type": "class",
                    "name": "Widget",
                    "complexity": 9,
                    "rank": "A",
                    "methods": [
                        {
                            "type": "method",
                            "name": "do_thing",
                            "classname": "Widget",
                            "complexity": 5,
                            "rank": "A",
                            "closures": [],
                        }
                    ],
                },
            ]
        }

        flattened = flatten_radon_json(radon_json)

        assert flattened == {
            "pkg/mod.py::top_level": {"complexity": 3, "rank": "A"},
            "pkg/mod.py::outer": {"complexity": 4, "rank": "A"},
            "pkg/mod.py::outer.inner": {"complexity": 2, "rank": "A"},
            "pkg/mod.py::Widget.do_thing": {"complexity": 5, "rank": "A"},
        }
        # The "class" aggregate entry must not appear as its own block.
        assert "pkg/mod.py::Widget" not in flattened

    def test_strips_temp_dir_prefix_from_module_name(self, tmp_path):
        radon_json = {
            str(tmp_path / "pkg" / "mod.py"): [
                {"type": "function", "name": "f", "complexity": 1, "rank": "A", "closures": []}
            ]
        }

        flattened = flatten_radon_json(radon_json, strip_prefix=tmp_path)

        assert "pkg/mod.py::f" in flattened


def _git(repo: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True)
    return result.stdout


@pytest.fixture
def git_repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test")
    return repo


def _commit_all(repo: Path, message: str) -> None:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)


class TestGitSnapshotIntegration:
    def test_adds_messy_function_above_grade_b_fails(self, git_repo):
        (git_repo / "mod.py").write_text("def existing():\n    return 1\n")
        _commit_all(git_repo, "base")

        messy = "\n".join(f"    if x == {i}:\n        return {i}" for i in range(15))
        (git_repo / "mod.py").write_text(f"def existing():\n    return 1\n\n\ndef messy(x):\n{messy}\n    return -1\n")
        _commit_all(git_repo, "add messy function")

        violations = check_touched_complexity("HEAD~1", "HEAD", repo_dir=git_repo)

        assert any(v["kind"] == "new_block_too_complex" and "messy" in v["qualified_name"] for v in violations)

    def test_increases_existing_function_complexity_fails(self, git_repo):
        (git_repo / "mod.py").write_text("def fn(x):\n    if x:\n        return 1\n    return 0\n")
        _commit_all(git_repo, "base")

        branches = "\n".join(f"    if x == {i}:\n        return {i}" for i in range(10))
        (git_repo / "mod.py").write_text(f"def fn(x):\n{branches}\n    return -1\n")
        _commit_all(git_repo, "increase complexity")

        violations = check_touched_complexity("HEAD~1", "HEAD", repo_dir=git_repo)

        assert any(v["kind"] == "complexity_regression" and v["qualified_name"].endswith("::fn") for v in violations)

    def test_improves_existing_function_passes(self, git_repo):
        branches = "\n".join(f"    if x == {i}:\n        return {i}" for i in range(10))
        (git_repo / "mod.py").write_text(f"def fn(x):\n{branches}\n    return -1\n")
        _commit_all(git_repo, "base")

        (git_repo / "mod.py").write_text("def fn(x):\n    return x\n")
        _commit_all(git_repo, "simplify")

        violations = check_touched_complexity("HEAD~1", "HEAD", repo_dir=git_repo)

        assert violations == []

    def test_unrelated_line_changes_leave_complexity_unchanged_and_pass(self, git_repo):
        (git_repo / "mod.py").write_text("def fn(x):\n    if x:\n        return 1\n    return 0\n")
        _commit_all(git_repo, "base")

        (git_repo / "mod.py").write_text(
            "# a harmless comment\ndef fn(x):\n    if x:\n        return 1\n    return 0\n"
        )
        _commit_all(git_repo, "add comment")

        violations = check_touched_complexity("HEAD~1", "HEAD", repo_dir=git_repo)

        assert violations == []

    def test_no_python_files_changed_passes(self, git_repo):
        (git_repo / "mod.py").write_text("def fn():\n    return 1\n")
        (git_repo / "README.md").write_text("hello\n")
        _commit_all(git_repo, "base")

        (git_repo / "README.md").write_text("hello world\n")
        _commit_all(git_repo, "docs only")

        violations = check_touched_complexity("HEAD~1", "HEAD", repo_dir=git_repo)

        assert violations == []

    def test_matches_methods_and_nested_blocks_by_qualified_name(self, git_repo):
        base_src = "class Widget:\n    def do_thing(self, x):\n        if x:\n            return 1\n        return 0\n"
        (git_repo / "mod.py").write_text(base_src)
        _commit_all(git_repo, "base")

        branches = "\n".join(f"        if x == {i}:\n            return {i}" for i in range(10))
        head_src = f"class Widget:\n    def do_thing(self, x):\n{branches}\n        return -1\n"
        (git_repo / "mod.py").write_text(head_src)
        _commit_all(git_repo, "increase method complexity")

        violations = check_touched_complexity("HEAD~1", "HEAD", repo_dir=git_repo)

        assert any(
            v["kind"] == "complexity_regression" and v["qualified_name"].endswith("::Widget.do_thing")
            for v in violations
        )
