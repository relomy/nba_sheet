from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

from nba_sheet.services import metrics
from nba_sheet.services.metrics import AVERAGED, ETR, FL, METRICS

SRC = Path(__file__).resolve().parents[1] / "src" / "nba_sheet"

# Config keys and persisted state keys are Metric keys, so they must never change.
PERSISTED_KEYS = ("ETR DK Points", "FL DK Points", "Averaged DK Points")

# Files allowed to spell a Metric key as a bare literal: the definition itself, and the TypedDict
# schemas and record parsers, which need literal field names.
ALLOWED_LITERAL_FILES = {
    "services/metrics.py",
    "services/types.py",
    "services/projections/provider_normalizer.py",
}
# Top-N analysis code is out of scope for the Metric definition work.
ALLOWED_LITERAL_FUNCTIONS = {
    ("services/dfs_sheet_domain.py", "_build_etr_topn_analysis_values"),
    ("services/lineup_pipeline.py", "_optimize_etr_top_n_lineups"),
    ("services/lineup_pipeline.py", "_compute_exposure_stats"),
}


def test_metric_keys_are_the_persisted_long_forms() -> None:
    assert (ETR.key, FL.key, AVERAGED.key) == PERSISTED_KEYS
    assert tuple(metric.key for metric in METRICS) == PERSISTED_KEYS


def test_display_names() -> None:
    assert (ETR.display_name, FL.display_name, AVERAGED.display_name) == ("ETR", "FL", "ETR/FL Averaged")


def test_projection_fields_stay_distinct_from_metric_keys() -> None:
    assert (ETR.projection_field, FL.projection_field, AVERAGED.projection_field) == (
        "DK Points",
        "DK Points",
        "Avg DK Points",
    )
    assert not {metric.projection_field for metric in METRICS} & set(PERSISTED_KEYS)


def test_default_notify_lineups_match_the_shipped_config() -> None:
    assert metrics.default_notify_lineups() == {
        "ETR DK Points": True,
        "FL DK Points": False,
        "Averaged DK Points": True,
    }


def test_default_notify_lineups_returns_a_fresh_dict() -> None:
    defaults = metrics.default_notify_lineups()
    defaults["ETR DK Points"] = False
    assert metrics.default_notify_lineups()["ETR DK Points"] is True


def test_display_name_for_key_falls_back_to_the_key() -> None:
    assert metrics.display_name_for_key("Averaged DK Points") == "ETR/FL Averaged"
    assert metrics.display_name_for_key("Mystery DK Points") == "Mystery DK Points"


def test_metric_is_frozen() -> None:
    with pytest.raises(AttributeError):
        ETR.key = "other"  # type: ignore[misc]


def _string_constants(path: Path) -> Iterator[tuple[str, str]]:
    """Yield (enclosing function name, string) for every non-docstring string constant."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            first = node.body[0] if node.body else None
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                docstrings.add(id(first.value))

    def visit(node: ast.AST, function: str) -> Iterator[tuple[str, str]]:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            function = node.name
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            yield function, node.value
        for child in ast.iter_child_nodes(node):
            yield from visit(child, function)

    yield from visit(tree, "")


def test_metric_keys_and_averaged_field_are_declared_only_in_the_metric_definition() -> None:
    needles = (*PERSISTED_KEYS, AVERAGED.projection_field)
    offenders = []
    for path in sorted(SRC.rglob("*.py")):
        relative = path.relative_to(SRC).as_posix()
        if relative in ALLOWED_LITERAL_FILES:
            continue
        for function, value in _string_constants(path):
            if (relative, function) in ALLOWED_LITERAL_FUNCTIONS:
                continue
            if any(needle in value for needle in needles):
                offenders.append(f"{relative}:{function}: {value!r}")
    assert offenders == []
