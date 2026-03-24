from __future__ import annotations

from typing import cast

from dfs_common.discord import WebhookSender

from nba_sheet.services.notifications_pipeline import handle_notifications_and_changes


class _BotFake:
    def __init__(self) -> None:
        self.messages: list[str] = []

    def send_message(self, message: str) -> None:
        self.messages.append(message)


def _player(name: str, position: str, points: float, salary: int = 5000) -> dict[str, object]:
    return {
        "Name": name,
        "Position": position,
        "Team": "MIN",
        "Salary": salary,
        "Minutes": 30.0,
        "ETR DK Points": points,
        "Tipoff (ET)": "2026-03-22 19:30",
    }


def _etr_optimal(lineup: list[dict[str, object]]) -> dict[str, dict[str, object]]:
    return {"ETR DK Points": {"Lineup": lineup, "Total Salary": 49800, "Total ETR DK Points": 266.9}}


def test_notifications_use_last_sent_baseline_when_intermediate_run_not_sent(
    temp_lineup_file, temp_metric_cache
) -> None:
    bot = _BotFake()
    notify_lineups = {"ETR DK Points": True}

    lineup_a = [
        _player("D. Jenkins", "PG", 31.7, 5500),
        _player("L. Shamet", "SG", 19.4, 3600),
        _player("D. Avdija", "SF", 44.5, 8400),
        _player("K. Porzingis", "PF", 32.7, 6200),
        _player("J. Duren", "C", 44.7, 8700),
        _player("B. Hyland", "G", 25.2, 4700),
        _player("N. Reid", "F", 30.7, 5500),
        _player("R. Gobert", "UTIL", 38.0, 7200),
    ]
    lineup_b = [
        _player("D. Jenkins", "PG", 31.8, 5500),
        _player("B. Hyland", "SG", 25.3, 4700),
        _player("D. Avdija", "SF", 44.6, 8400),
        _player("K. Porzingis", "PF", 32.8, 6200),
        _player("J. Duren", "C", 44.8, 8700),
        _player("B. Scheierman", "G", 19.5, 3600),
        _player("N. Reid", "F", 30.8, 5500),
        _player("R. Gobert", "UTIL", 38.1, 7200),
    ]

    # Initial run is sent and becomes baseline.
    handle_notifications_and_changes(
        _etr_optimal(lineup_a),
        cast(WebhookSender, bot),
        required_players=[],
        ignored_players=[],
        constraint_conflicts=[],
        etr_data_available=True,
        combined_dict={},
        notify_lineups=notify_lineups,
        send_notifications=True,
    )
    assert len(bot.messages) == 1

    # Intermediate run is not sent and should not advance baseline.
    handle_notifications_and_changes(
        _etr_optimal(lineup_b),
        cast(WebhookSender, bot),
        required_players=[],
        ignored_players=[],
        constraint_conflicts=[],
        etr_data_available=True,
        combined_dict={},
        notify_lineups=notify_lineups,
        send_notifications=False,
    )
    assert len(bot.messages) == 1

    # Returning to the last sent lineup should produce no new alert.
    handle_notifications_and_changes(
        _etr_optimal(lineup_a),
        cast(WebhookSender, bot),
        required_players=[],
        ignored_players=[],
        constraint_conflicts=[],
        etr_data_available=True,
        combined_dict={},
        notify_lineups=notify_lineups,
        send_notifications=True,
    )
    assert len(bot.messages) == 1
