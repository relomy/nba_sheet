"""Run the pipeline end to end across two runs: zero-projection players keep a baseline for Player deltas."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, cast

import pytest

import nba_sheet.services.projections_pipeline as projections_module
from nba_sheet.pipeline import PipelineDeps, run_pipeline
from nba_sheet.services.final_outputs import FinalOutputsWriter
from nba_sheet.services.notifications_pipeline import handle_notifications_and_changes
from nba_sheet.services.projections_pipeline import create_combined_projections, process_flabs_projections
from nba_sheet.services.types import OptimalLineups
from tests.lineup_notification_helpers import (
    FixedClock,
    InMemoryNotificationStateStore,
    RecordingSender,
    lineup_entry,
    opto,
)

FL = "FL DK Points"
AVERAGED = "Averaged DK Points"


class _Sheet:
    def get_ignored_players(self) -> list[str]:
        return []


def _etr_row(points: float, minutes: float) -> dict[str, Any]:
    return {"Team": "MIN", "DK Position": "PG", "DK Salary": "5000", "DK Points": points, "Minutes": minutes}


def _fl_row(points: float, minutes: float) -> dict[str, Any]:
    return {"Team": "MIN", "DK Points": points, "Minutes": minutes}


def _run(
    store: InMemoryNotificationStateStore,
    sender: RecordingSender,
    etr: dict[str, Any],
    flabs: dict[str, Any],
    optimal_lineups: OptimalLineups,
) -> None:
    sheet = _Sheet()
    setup_data = {
        "sheet": sheet,
        "bot": sender,
        "required_players": [],
        "ignored_players": [],
        "constraint_conflicts": [],
        "required_players_signature": "",
        "ignored_players_signature": "",
        "notify_lineups": {FL: True, AVERAGED: True},
        "send_notifications": True,
        "lineup_notification_delta_threshold": 0.0,
        "etr_changed": True,
        "constraints_changed": False,
        "flabs_service": object(),
        "flabs_disabled": False,
        "topn_structure_notification_enabled": False,
        "topn_structure_notification_cooldown_minutes": 15,
        "topn_structure_exposure_move_threshold": 20.0,
        "topn_structure_stabilization_runs": 2,
        "topn_structure_movers_count": 5,
        "topn_structure_movers_hard_cap": 7,
        "topn_structure_tier_max_names": 8,
    }
    deps = PipelineDeps(
        setup_services_and_config=lambda force_update: cast(Any, setup_data),
        check_update_conditions=lambda _data: True,
        fetch_etr_data=lambda _data: (etr, etr, True, None),
        fetch_flabs_data=lambda _data: (flabs, None),
        get_schedule_data=lambda _data: ({}, {}),
        enrich_with_schedule=lambda *_args: None,
        write_etr_sheet=lambda *_args: None,
        process_flabs_projections=process_flabs_projections,
        write_flabs_sheet=lambda *_args: None,
        create_combined_projections=create_combined_projections,
        write_combined_sheet=lambda *_args: None,
        optimize_lineups=lambda *_args: (optimal_lineups, None),
        handle_notifications_and_changes=handle_notifications_and_changes,
        write_final_outputs=cast(FinalOutputsWriter, lambda *_args, **_kwargs: None),
        write_last_updated=lambda *_args: None,
        notification_state_store=store,
        clock=FixedClock(datetime(2026, 3, 22, 18, 0, tzinfo=timezone.utc)),
    )
    run_pipeline(deps, force_update=False, last_updated_file="last.json")


def _opto(metric: str, rows: list[tuple[str, str, float]]):
    return opto(metric, [lineup_entry(metric, name, position, points) for position, name, points in rows])


@pytest.fixture(autouse=True)
def _alias_files(tmp_path, monkeypatch):
    alias_path = tmp_path / "aliases.json"
    alias_path.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(projections_module, "ALIAS_FILE", str(alias_path))
    monkeypatch.setattr(projections_module, "UNMATCHED_FILE", str(tmp_path / "unmatched.json"))


def test_fl_and_averaged_player_at_zero_in_run_one_shows_full_change_in_run_two() -> None:
    store = InMemoryNotificationStateStore()
    sender = RecordingSender()
    etr_run_one = {"Ace": _etr_row(31.0, 33.0), "Bee": _etr_row(24.0, 30.0), "Dee": _etr_row(20.0, 28.0)}
    etr_run_two = {"Ace": _etr_row(31.0, 33.0), "Bee": _etr_row(24.0, 30.0), "Dee": _etr_row(20.0, 28.0)}
    flabs_run_one = {"Ace": _fl_row(30.0, 32.0), "Bee": _fl_row(25.0, 30.0), "Dee": _fl_row(0.0, 0.0)}
    flabs_run_two = {"Ace": _fl_row(30.0, 32.0), "Bee": _fl_row(25.0, 30.0), "Dee": _fl_row(28.0, 30.0)}

    _run(
        store,
        sender,
        etr_run_one,
        flabs_run_one,
        {
            FL: _opto(FL, [("PG", "Ace", 30.0), ("SG", "Bee", 25.0)]),
            AVERAGED: _opto(AVERAGED, [("PG", "Ace", 30.5), ("SG", "Bee", 24.5)]),
        },
    )
    _run(
        store,
        sender,
        etr_run_two,
        flabs_run_two,
        {
            FL: _opto(FL, [("PG", "Ace", 30.0), ("SG", "Dee", 28.0)]),
            AVERAGED: _opto(AVERAGED, [("PG", "Ace", 30.5), ("SG", "Dee", 24.0)]),
        },
    )

    assert len(sender.messages) == 4
    assert sender.messages[2] == (
        "🚨 FL Opto changed (ETR n/a | FL n/a)\n"
        "Total: 58.0 pts (Δ +3.0) | $10,000\n"
        "\n"
        "Changes:\n"
        "```text\n"
        "SG ➕ Dee (28.0) ➖ Bee\n"
        "```\n"
        "Deltas:\n"
        "```text\n"
        "Dee  🟢+28.0 pts  🟢+30.0 min\n"
        "```\n"
        "Full lineup:\n"
        "```text\n"
        "PS  PLAYER  TM   TIP   SAL   PTS\n"
        "PG  Ace     MIN  ?    5000  30.0\n"
        "SG  Dee     MIN  ?    5000  28.0\n"
        "```"
    )
    assert sender.messages[3] == (
        "🚨 ETR/FL Averaged Opto changed (ETR n/a | FL n/a)\n"
        "Total: 54.5 pts (Δ -0.5) | $10,000\n"
        "\n"
        "Changes:\n"
        "```text\n"
        "SG ➕ Dee (24.0) ➖ Bee\n"
        "```\n"
        "Deltas:\n"
        "```text\n"
        "Dee  🟢+24.0 pts\n"
        "```\n"
        "Full lineup:\n"
        "```text\n"
        "PS  PLAYER  TM   TIP   SAL   PTS\n"
        "PG  Ace     MIN  ?    5000  30.5\n"
        "SG  Dee     MIN  ?    5000  24.0\n"
        "```"
    )


def test_zero_projection_fl_players_join_the_full_table_without_joining_the_unmatched_report(tmp_path) -> None:
    etr = {"Ace": _etr_row(31.0, 33.0)}
    flabs = {"Ace": _fl_row(30.0, 32.0), "Zed Nobody": _fl_row(0.0, 0.0)}

    scored, full = process_flabs_projections(flabs, etr, etr, True, {}, {})

    assert sorted(scored) == ["Ace"]
    assert sorted(full) == ["Ace", "Zed Nobody"]
    assert full["Zed Nobody"]["DK Points"] == 0.0
    assert not (tmp_path / "unmatched.json").exists()
