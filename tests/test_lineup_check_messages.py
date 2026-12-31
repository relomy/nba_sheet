"""What the Lineup check says (docs/lineup-check.md), with made-up players and numbers."""

import pytest

from nba_sheet.services.etr_outcome import LastEtrCheck
from tests.lineup_check_helpers import LINEUP, TWO_SWAPS, Slate, at

UNCHANGED = """**✅ Lineup check: no changes since 4:10 PM**
First game 7:00 PM ET · 254.3 points
Alder, Birch, Cedar, Dogwood, Elm, Winter, Gum, Hazel
*Projections updated 6:42 PM*"""
SWAPPED = """**🔄 Lineup check: 2 swaps just now**
First game 7:00 PM ET · 253.9 points
**Out:** Birch, C.Winter
**In:** Ilex, D.Winter
*Projections updated 6:42 PM*"""
OUT_OF_DATE = """**⚠️ Lineup check: projections may be out of date**
First game 7:00 PM ET · last updated 5:05 PM
Check for late news before you lock your lineup."""
WARNING = "\n⚠️ *Couldn't check for newer projections since 6:34 PM*"


@pytest.fixture
def slate(tmp_path):
    return Slate(tmp_path)


def test_no_change_names_the_lineup_and_when_it_last_changed(slate):
    slate.morning_then(at(18, 50))

    slate.saved_run()

    assert slate.bot.messages == [UNCHANGED]


def test_a_change_in_the_same_run_sends_the_check_in_place_of_the_alert(slate):
    slate.morning_then(at(18, 50))

    slate.full_run(TWO_SWAPS)

    assert slate.bot.messages == [SWAPPED]


def test_the_alerts_baseline_moves_on_when_the_check_replaces_it(slate):
    slate.morning_then(at(18, 50))

    slate.full_run(TWO_SWAPS)
    slate.full_run(TWO_SWAPS)

    assert slate.bot.messages == [SWAPPED]
    assert slate.names_in("last_notified_lineup") == list(TWO_SWAPS)
    assert slate.etr_state()["last_notified_projections"]["Ivy Ilex"]["points"] == 29.6
    assert slate.etr_state()["undelivered"] is False


def test_no_change_counts_from_a_change_nobody_was_told_about(slate):
    slate.full_run()
    slate.clock.now = at(17, 30)
    slate.settings = {"notify_lineups": {"ETR DK Points": False}}
    slate.full_run(TWO_SWAPS)
    slate.bot.messages.clear()
    slate.settings = {}
    slate.clock.now = at(18, 50)

    slate.saved_run()

    assert slate.bot.messages[0].startswith("**✅ Lineup check: no changes since 5:30 PM**")


def test_a_slot_change_is_not_a_change(slate):
    slate.morning_then(at(18, 50))

    slate.full_run((LINEUP[1], LINEUP[0], *LINEUP[2:]))

    assert slate.bot.messages[0].startswith("**✅ Lineup check: no changes since 4:10 PM**")


@pytest.mark.parametrize(("names", "expected"), [(LINEUP, UNCHANGED), (TWO_SWAPS, SWAPPED)], ids=["same", "swaps"])
def test_a_missed_check_adds_the_warning_line(slate, names, expected):
    slate.morning_then(at(18, 50))
    slate.etr_check = LastEtrCheck(missed=True, succeeded_at=at(18, 34))

    slate.full_run(names)

    assert slate.bot.messages == [expected + WARNING]


@pytest.mark.parametrize(
    "etr_check",
    [
        LastEtrCheck(missed=True, succeeded_at=at(17, 5)),
        LastEtrCheck(missed=True, succeeded_at=None),
        LastEtrCheck(missed=False, succeeded_at=at(17, 50)),
        None,
    ],
    ids=["missed, over an hour ago", "never succeeded", "not missed, an hour ago", "status unknown"],
)
def test_projections_too_old_to_vouch_for(slate, etr_check):
    slate.projections_at = at(17, 5)
    slate.morning_then(at(18, 50))
    slate.etr_check = etr_check

    slate.saved_run()

    assert slate.bot.messages == [OUT_OF_DATE]


def test_the_out_of_date_message_is_left_to_the_stale_going_into_lock_alert(slate):
    slate.morning_then(at(18, 50))
    slate.etr_check = LastEtrCheck(missed=True, succeeded_at=at(17, 5))
    slate.stale_alerted = ["2026-03-22"]

    slate.saved_run()
    assert slate.bot.messages == []

    slate.etr_check = LastEtrCheck(missed=False, succeeded_at=at(18, 52))
    slate.saved_run()
    assert len(slate.check_messages()) == 1


def test_the_card_carries_the_same_text_and_the_dashboard_button(slate):
    slate.settings = {"discord_components_v2": True, "dashboard_url": "https://example.test/nba"}
    slate.morning_then(at(18, 50))

    slate.saved_run()

    button = {"type": 2, "style": 5, "label": "Open Dashboard", "url": "https://example.test/nba"}
    assert slate.bot.components == [
        [
            {
                "type": 17,
                "accent_color": 0x57F287,
                "components": [{"type": 10, "content": UNCHANGED}, {"type": 1, "components": [button]}],
            }
        ]
    ]
    assert slate.bot.messages == []
