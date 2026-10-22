from __future__ import annotations

import pytest

from nba_sheet.services import metrics
from nba_sheet.services.metrics import AVERAGED, ETR, FL, METRICS

# Config keys and persisted state keys are Metric keys, so they must never change.
PERSISTED_KEYS = ("ETR DK Points", "FL DK Points", "Averaged DK Points")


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
