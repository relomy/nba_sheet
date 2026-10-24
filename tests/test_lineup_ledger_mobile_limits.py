"""Ticket #67: complete, width-limited primary ledgers through the public pipeline."""

from __future__ import annotations

import copy
import json
from datetime import timedelta
from pathlib import Path
from typing import cast

import pytest
import requests
from dfs_common.discord import WebhookSender

from nba_sheet.services import lineup_notification_rendering as rendering
from nba_sheet.services import topn_structure_notification_state as topn_state
from nba_sheet.services.notifications_pipeline import handle_notifications_and_changes
from nba_sheet.services.types import EtrTopNAnalysis, LineupResult
from tests.lineup_notification_helpers import (
    FIXED_NOW,
    FixedClock,
    InMemoryNotificationStateStore,
    RecordingSender,
    lineup_entry,
    opto,
    projection_table,
)

ETR = "ETR DK Points"
SLOTS = ["PG", "SG", "SF", "PF", "C", "G", "F", "UTIL"]


@pytest.fixture(autouse=True)
def _temp_topn_state_file(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(topn_state, "TOPN_NOTIFICATION_STATE_FILE_OVERRIDE", tmp_path / "topn.json")


def _lineup(names: list[str], points: float) -> LineupResult:
    return opto(ETR, [lineup_entry(ETR, name, slot, points) for name, slot in zip(names, SLOTS, strict=True)])


def _texts(card: dict) -> list[str]:
    return [part["content"] for part in card["components"] if part["type"] == 10]


def _table_and_ledger(sender: RecordingSender) -> tuple[str, str]:
    if sender.messages:
        [text] = sender.messages
        table, ledger = text.split("───\n")
        return "```diff\n" + table.split("```diff\n", 1)[1].rstrip(), ledger
    [[card]] = sender.components
    contents = _texts(card)
    return contents[-2], contents[-1]


def _assert_delivered(store: InMemoryNotificationStateStore, new: LineupResult) -> None:
    saved = store.load()[ETR]
    assert (saved["last_notified_lineup"], saved["undelivered"]) == (new, False)


def _notify(
    sender: RecordingSender | WebhookSender,
    old: LineupResult,
    new: LineupResult,
    *,
    cards: bool = True,
    store: InMemoryNotificationStateStore | None = None,
    undelivered: bool = False,
    analysis: EtrTopNAnalysis | None = None,
    projections: dict[str, tuple[float, float]] | None = None,
    required: list[str] | None = None,
    ignored: list[str] | None = None,
) -> InMemoryNotificationStateStore:
    store = store or InMemoryNotificationStateStore(
        {
            ETR: {
                "current_lineup": old,
                "last_notified_lineup": old,
                "last_notified_projections": {name: {"points": 40.0, "minutes": 30.0} for name in (projections or {})},
                "pending_bootstrap_notification": False,
                "undelivered": undelivered,
                "undelivered_debug_note": None,
            }
        }
    )
    handle_notifications_and_changes(
        {ETR: new},
        cast(WebhookSender, sender),
        required_players=required or [],
        ignored_players=ignored or [],
        constraint_conflicts=[],
        etr_data_available=True,
        combined_dict={},
        notify_lineups={ETR: True},
        send_notifications=True,
        etr_last_updated=FIXED_NOW - timedelta(minutes=1),
        flabs_last_updated=None,
        lineup_notification_delta_threshold=0.0,
        etr_dict=projection_table(projections or {}),
        flabs_dict={},
        combined_all_dict={},
        state_store=store,
        clock=FixedClock(),
        discord_components_v2=cards,
        spreadsheet_id="SHEET",
        etr_topn_analysis=analysis,
        topn_structure_stabilization_runs=1,
    )
    return store


@pytest.mark.parametrize("delivery", ["card", "text", "fallback"])
def test_all_player_rebuild_packs_every_name_and_fits_an_oversized_outgoing_name(delivery: str) -> None:
    old = _lineup(
        [
            "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijk",
            "OldBravo",
            "OldCharlie",
            "OldDelta",
            "OldEcho",
            "OldFoxtrot",
            "OldGolf",
            "OldHotel",
        ],
        40.0,
    )
    new = _lineup(
        [
            "NewAlphaaaaaaaaa",
            "NewBravooooooooo",
            "NewCharlie",
            "NewDelta",
            "NewEcho",
            "NewFoxtrot",
            "NewGolf",
            "NewHotel",
        ],
        42.0,
    )
    sender = RecordingSender(fail_on_calls=(1,) if delivery == "fallback" else ())

    store = _notify(sender, old, new, cards=delivery != "text")

    ledger = (
        "```diff\n"
        "+ IN  NewAlphaaaaaaaaa\n"
        "+ IN  NewBravooooooooo · NewCharlie\n"
        "+ IN  NewDelta · NewEcho · NewFoxtrot\n"
        "+ IN  NewGolf · NewHotel\n"
        "- OUT ABCDEFGHIJKLMNOPQRSTUVWXYZabcde…\n"
        "- OUT OldBravo · OldCharlie · OldDelta\n"
        "- OUT OldEcho · OldFoxtrot · OldGolf\n"
        "- OUT OldHotel\n"
        "```"
    )
    table, sent_ledger = _table_and_ledger(sender)
    assert sent_ledger == ledger
    assert len(sender.failed_components) == (delivery == "fallback")
    assert "POS PLAYER" in table
    assert table.split("- out ", 1)[1] == (
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabc…\n- out OldBravo·OldCharlie·OldDelta\n"
        "- out OldEcho·OldFoxtrot·OldGolf\n- out OldHotel\n```"
    )
    _assert_delivered(store, new)


def _topn_analysis(counts: list[int]) -> EtrTopNAnalysis:
    names = [f"Top{index:02d}abcdefghijklmnopqrstuvwxy" for index in range(24)]
    return cast(
        EtrTopNAnalysis,
        {
            "requested_count": 20,
            "found_count": 20,
            "min_lineup_diff": 2,
            "must_have_min_appearances": 15,
            "core_locks": [name for name, count in zip(names, counts, strict=True) if count == 20],
            "must_haves": [name for name, count in zip(names, counts, strict=True) if 15 <= count < 20],
            "strong_pool": [name for name, count in zip(names, counts, strict=True) if 5 <= count < 15],
            "exposures": [
                {
                    "name": name,
                    "team": "MIL",
                    "position": "PF/C",
                    "appearances": count,
                    "exposure_pct": count * 5.0,
                    "avg_points": 50.0,
                }
                for name, count in zip(names, counts, strict=True)
            ],
            "ranked_lineups": [],
            "warning": None,
        },
    )


def _seed_topn() -> None:
    state = topn_state.default_notification_state()
    state["last_sent_topn_snapshot"] = topn_state.normalize_topn_snapshot(_topn_analysis([6] * 8 + [20] * 8 + [15] * 8))
    state["last_topn_alert_sent_at"] = FIXED_NOW - timedelta(hours=1)
    topn_state.save_notification_state(state)


def _maximum_run(sender: RecordingSender) -> tuple[LineupResult, EtrTopNAnalysis, InMemoryNotificationStateStore]:
    old_names = [f"Old{index}abcdefghijklmnopqrstuvwxyz" for index in range(8)]
    new_names = [f"New{index}abcdefghijklmnopqrstuvwxyz" for index in range(8)]
    old, new = _lineup(old_names, 40.0), _lineup(new_names, 42.0)
    tip = FIXED_NOW + timedelta(hours=1)
    for entry in new["Lineup"]:
        entry.update({"Tipoff (ET)": "2026-03-22 19:00", "TipoffSortKey": str(int(tip.timestamp()))})
    projections = {name: (42.0 if name in new_names else 38.0, 34.0) for name in old_names + new_names}
    analysis = _topn_analysis([20] * 8 + [15] * 8 + [6] * 8)
    _seed_topn()
    store = _notify(
        sender, old, new, analysis=analysis, projections=projections, required=new_names[:2], ignored=old_names[:2]
    )
    return new, analysis, store


@pytest.fixture
def maximum_message() -> tuple[RecordingSender, LineupResult, EtrTopNAnalysis, InMemoryNotificationStateStore]:
    sender = RecordingSender()
    new, analysis, store = _maximum_run(sender)
    return sender, new, analysis, store


def _block(contents: list[str], prefix: str) -> str:
    return next(content for content in contents if content.startswith(prefix))


def test_full_rebuild_and_maximum_topn_keep_every_roster_member(maximum_message) -> None:
    sender, new, _, store = maximum_message
    [[primary, _]] = sender.components
    ledger = _block(_texts(primary), "```diff\n+ IN")
    assert [line for line in ledger.splitlines() if line.startswith("+ IN")] == [
        f"+ IN  New{index}abcdefghijklmnopqrstuvwxyz" for index in range(8)
    ]
    assert [line for line in ledger.splitlines() if line.startswith("- OUT")] == [
        f"- OUT Old{index}abcdefghijklmnopqrstuvwxyz" for index in range(8)
    ]
    _assert_delivered(store, new)


def test_maximum_combined_primary_preserves_headers_lock_and_player_notes(maximum_message) -> None:
    sender, _, _, _ = maximum_message
    [[primary, _]] = sender.components
    contents = _texts(primary)
    table = _block(contents, "```diff\n  POS")
    assert all(label in table for label in ["POS PLAYER", "TIP", "SAL", "PTS"])
    assert "lock <t:" in contents[0]
    assert "Required players:" in contents[-1]
    assert "Ignored players:" in contents[-1]


def test_maximum_combined_topn_keeps_three_full_tiers_and_seven_movers_unchanged(maximum_message) -> None:
    sender, new, analysis, _ = maximum_message
    [[_, topn]] = sender.components
    assert topn["components"][1]["content"].count("\n+") == 7
    assert "(+1 tied)" in topn["components"][1]["content"]
    # Public standalone delivery is the reference: combining primary must preserve Top-N byte for byte.
    _seed_topn()
    standalone = RecordingSender()
    _notify(standalone, new, new, analysis=analysis)
    assert standalone.components == [[topn]]


def test_maximum_combined_rejection_keeps_primary_ledger_and_topn_fallback(maximum_message) -> None:
    combined, new, analysis, _ = maximum_message
    [[primary, _]] = combined.components
    ledger = _block(_texts(primary), "```diff\n+ IN")
    fallback = RecordingSender(fail_on_calls=(1,))
    _maximum_run(fallback)
    assert fallback.failed_components == combined.components
    assert fallback.messages[0].endswith("\n```\n───")
    assert fallback.messages[1].startswith(ledger + "\nRequired players:")
    assert len(fallback.messages) == 3
    _seed_topn()
    text_only = RecordingSender()
    _notify(text_only, new, new, analysis=analysis, cards=False)
    assert fallback.messages[2:] == text_only.messages


@pytest.mark.parametrize("cards", [True, False])
def test_shortcuts_collisions_and_unicode_share_names_across_table_and_mixed_ledger(
    tmp_path, monkeypatch, cards: bool
) -> None:
    shortcuts = tmp_path / "shortcuts.json"
    shortcuts.write_text(json.dumps({"Stephen Curry": "Chef"}))
    monkeypatch.setenv("NBA_SHEET_NAME_SHORTCUTS_FILE", str(shortcuts))
    rendering._load_name_shortcuts.cache_clear()
    old = _lineup(
        [
            "Jaylin Williams",
            "Jalen Williams",
            "Olivia Brown",
            "Kenrich Williams",
            "John Brown",
            "James Brown",
            "Stephen Curry",
            "Émile Dupont",
        ],
        40.0,
    )
    new = _lineup(
        [
            "Jalen Williams",
            "Jaylin Williams",
            "Kenrich Williams",
            "John Brown",
            "James Brown",
            "Stephen Curry",
            "王 大明",
            "Alicé Dupont",
        ],
        42.0,
    )
    sender = RecordingSender()

    try:
        _notify(sender, old, new, cards=cards)
    finally:
        rendering._load_name_shortcuts.cache_clear()

    ledger = (
        "```diff\n"
        "+ IN  大明 · A.Dupont\n"
        "- OUT O.Brown · É.Dupont\n"
        "\n"
        "↻ MOVE Jalen Williams  SG → PG\n"
        "       Jaylin Williams PG → SG\n"
        "       K.Williams      PF → SF\n"
        "       John Brown      C → PF\n"
        "       James Brown     G → C\n"
        "       Chef            F → G\n"
        "```"
    )
    table, sent_ledger = _table_and_ledger(sender)
    assert sent_ledger == ledger
    assert all(
        name in table
        for name in [
            "Jalen Will",
            "Jaylin Wil",
            "K.Williams",
            "John Brown",
            "James Brown",
            "Chef",
            "大明",
            "A.Dupont",
            "É.Dupont",
            "O.Brown",
        ]
    )
    assert table.count("↻") == 6


def test_oversized_unicode_moves_keep_directions_and_retry_the_complete_ledger() -> None:
    names = ["界界界界界界界界界界界界界界界界界界界界", "短", "Ace", "Bee", "Cee", "Dee", "Eff", "Gee"]
    old = _lineup(names, 40.0)
    new = _lineup([*names[1:], names[0]], 42.0)
    failed = RecordingSender(fail_on_calls=(1, 2))

    store = _notify(failed, old, new, undelivered=True)

    saved = store.load()[ETR]
    assert (saved["last_notified_lineup"], saved["current_lineup"], saved["undelivered"]) == (old, new, True)
    sender = RecordingSender()
    _notify(sender, old, new, store=store)

    [[card]] = sender.components
    contents = _texts(card)
    ledger = (
        "```diff\n"
        "↻ MOVE 短                      SG → PG\n"
        "       Ace                     SF → SG\n"
        "       Bee                     PF → SF\n"
        "       Cee                     C → PF\n"
        "       Dee                     G → C\n"
        "       Eff                     F → G\n"
        "       Gee                     UT → F\n"
        "       界界界界界界界界界界界… PG → UT\n"
        "```"
    )
    assert contents[-1] == ledger
    assert failed.failed_components == sender.components
    assert failed.failed_messages[0].endswith("───\n" + ledger)
    assert contents[-2].count("↻") == 8
    assert "↻PG" in contents[-2]
    assert "↻UT" in contents[-2]
    assert "· 8 moves" in contents[0]
    _assert_delivered(store, new)


@pytest.mark.parametrize("cards", [True, False])
def test_wide_unicode_lists_pack_between_players_and_oversized_collisions_stay_distinct(cards: bool) -> None:
    old = _lineup(
        ["一一一一", "二二二二", "三三三三", "四四四四", "五五五五", "六六六六", "七七七七", "八八八八"], 40.0
    )
    new = _lineup(
        [
            "Jalen abcdefghijklmnopqrstuvwxyzabcdefghijk",
            "Jaylin abcdefghijklmnopqrstuvwxyzabcdefghijk",
            "九九九九",
            "十十十十",
            "王王王王",
            "李李李李",
            "張張張張",
            "劉劉劉劉",
        ],
        42.0,
    )
    sender = RecordingSender()

    _notify(sender, old, new, cards=cards)

    ledger = (
        "```diff\n"
        "+ IN  Jalen abcdefghijklmnopqrstuvwxy…\n"
        "+ IN  Jaylin abcdefghijklmnopqrstuvwx…\n"
        "+ IN  九九九九 · 十十十十 · 王王王王\n"
        "+ IN  李李李李 · 張張張張 · 劉劉劉劉\n"
        "- OUT 一一一一 · 二二二二 · 三三三三\n"
        "- OUT 四四四四 · 五五五五 · 六六六六\n"
        "- OUT 七七七七 · 八八八八\n"
        "```"
    )
    if cards:
        [[card]] = sender.components
        assert card["components"][-2] == {"type": 10, "content": ledger}
    else:
        [text] = sender.messages
        assert text.endswith("───\n" + ledger)


def _attributed_stress_run(
    sender: RecordingSender | WebhookSender,
    *,
    swaps: int = 8,
    cards: bool = True,
    store: InMemoryNotificationStateStore | None = None,
    wide: bool = False,
) -> tuple[LineupResult, EtrTopNAnalysis, InMemoryNotificationStateStore]:
    # 32-column names fill roster rows; synthetic numbers stress all numeric columns.
    old_names = _stress_names("Old", 8, wide)
    incoming = _stress_names("New", swaps, wide)
    new_names = incoming + old_names[: 8 - swaps] if swaps else old_names[1:] + old_names[:1]
    old, new = _lineup(old_names, 40.0), _lineup(new_names, 1039.9)
    tip = FIXED_NOW + timedelta(hours=1)
    for entry in new["Lineup"]:
        entry.update({"Salary": 15000, "Tipoff (ET)": "2026-03-22 19:00", "TipoffSortKey": str(int(tip.timestamp()))})
    projections = {name: (1039.9 if name in new_names else -959.9, 129.5) for name in old_names + incoming}
    analysis = _topn_analysis([20] * 8 + [15] * 8 + [6] * 8)
    _seed_topn()
    store = _notify(
        sender,
        old,
        new,
        cards=cards,
        store=store,
        undelivered=True,
        analysis=analysis,
        projections=projections,
        required=new_names[:2],
        ignored=old_names[:2] if wide else old_names[-2:],
    )
    return new, analysis, store


def _assert_stress_attribution(ledger: str, swaps: int) -> None:
    lines = ledger.splitlines()
    assert [line for line in lines if line.startswith("+ IN")] == [
        f"+ IN  New{index}abcdefghijklmnopqrstuvwxyzab" for index in range(swaps)
    ]
    assert [line for line in lines if line.startswith("- OUT")] == [
        f"- OUT Old{index}abcdefghijklmnopqrstuvwxyzab" for index in range(8 - swaps, 8)
    ]
    assert [line for line in lines if line.startswith("+     ")] == [
        f"+     New{index}abcdefgh… +999.9 (+99.5 min)" for index in range(swaps)
    ]
    assert [line for line in lines if line.startswith("-     ")] == [
        f"-     Old{index}abcdefgh… −999.9 (+99.5 min)" for index in range(8 - swaps, 8)
    ]


@pytest.mark.parametrize("swaps", range(9))
def test_attributed_numeric_extremes_and_every_swap_move_mix_fit_with_unchanged_maximum_topn(swaps: int) -> None:
    sender = RecordingSender()
    new, analysis, store = _attributed_stress_run(sender, swaps=swaps)
    [[primary, topn]] = sender.components
    contents = _texts(primary)
    ledger = contents[-2]
    _assert_stress_attribution(ledger, swaps)
    _assert_stress_moves(ledger, swaps)
    assert ("Why:" in "\n".join(contents)) == (swaps == 0)
    _assert_delivered(store, new)
    # Identical public standalone Top-N output proves primary packing cannot trim it.
    standalone = RecordingSender()
    _seed_topn()
    _notify(standalone, new, new, analysis=analysis)
    assert standalone.components == [[topn]]


def test_maximum_attributed_rebuild_retries_without_advancing_its_projection_baseline() -> None:
    sender = RecordingSender(fail_on_calls=(1, 2, 3))
    new, _, store = _attributed_stress_run(sender)
    saved = store.load()[ETR]
    assert saved["undelivered"] is True
    assert saved["last_notified_lineup"] != new
    assert saved["last_notified_projections"] == {
        f"{prefix}{index}abcdefghijklmnopqrstuvwxyzab": {"points": 40.0, "minutes": 30.0}
        for prefix in ["Old", "New"]
        for index in range(8)
    }
    retry = RecordingSender()
    _attributed_stress_run(retry, store=store)
    assert retry.components == sender.failed_components
    [[primary, _]] = retry.components
    ledger = _texts(primary)[-2]
    _assert_stress_attribution(ledger, 8)
    expected = json.loads((Path(__file__).parent / "fixtures/lineup_ledger_fallback.json").read_text())
    # A failure in the first text chunk stops that primary; Top-N still attempts its own delivery.
    assert sender.failed_messages == [expected[0], expected[2]]
    _assert_delivered(store, new)


def _assert_stress_moves(ledger: str, swaps: int) -> None:
    old_indices = list(range(8 - swaps)) if swaps else [1, 2, 3, 4, 5, 6, 7, 0]
    slots = ["PG", "SG", "SF", "PF", "C", "G", "F", "UT"]
    assert [line for line in ledger.splitlines() if " → " in line] == [
        ("↻ MOVE " if index == 0 else "       ")
        + f"Old{old_index}abcdefghijklmnopqr… {slots[old_index]} → {slots[index + swaps]}"
        for index, old_index in enumerate(old_indices)
    ]


@pytest.mark.parametrize("delivery", ["text", "fallback"])
def test_maximum_numeric_attribution_keeps_primary_and_topn_text_on_delivery(delivery: str) -> None:
    sender = RecordingSender(fail_on_calls=(1,) if delivery == "fallback" else ())
    new, analysis, store = _attributed_stress_run(sender, cards=delivery != "text")
    primary_head, primary_tail, topn = sender.messages
    primary = primary_head + "\n" + primary_tail
    ledger = primary.split("───\n", 1)[1].split("Required players:", 1)[0].rstrip()
    _assert_stress_attribution(ledger, 8)
    _assert_delivered(store, new)
    standalone = RecordingSender()
    _seed_topn()
    _notify(standalone, new, new, analysis=analysis, cards=False)
    assert standalone.messages == [topn]


def _stress_names(prefix: str, count: int, wide: bool) -> list[str]:
    return [
        f"{prefix}{index}" + ("界" * 20 if wide and index >= 2 else "abcdefghijklmnopqrstuvwxyzab")
        for index in range(count)
    ]


@pytest.mark.parametrize("delivery", ["card", "text", "fallback"])
def test_oversized_unicode_names_keep_attributed_deltas_with_maximum_topn(delivery: str) -> None:
    sender = RecordingSender(fail_on_calls=(1,) if delivery == "fallback" else ())
    new, _, store = _attributed_stress_run(sender, cards=delivery != "text", wide=True)
    if delivery == "card":
        [[primary, _]] = sender.components
        ledger = _block(_texts(primary), "```diff\n+ IN")
    else:
        ledger = sender.messages[0].split("───\n", 1)[1].split("Required players:", 1)[0].rstrip()
    lines = ledger.splitlines()
    assert [line for line in lines if line.startswith("+ IN  New")][2:] == [
        f"+ IN  New{index}界界界界界界界界界界界界界…" for index in range(2, 8)
    ]
    assert [line for line in lines if line.startswith("- OUT Old")][2:] == [
        f"- OUT Old{index}界界界界界界界界界界界界界…" for index in range(2, 8)
    ]
    assert [line for line in lines if line.startswith("+     New")][2:] == [
        f"+     New{index}界界界界… +999.9 (+99.5 min)" for index in range(2, 8)
    ]
    assert [line for line in lines if line.startswith("-     Old")][2:] == [
        f"-     Old{index}界界界界… −999.9 (+99.5 min)" for index in range(2, 8)
    ]
    _assert_delivered(store, new)


def _captured_webhook(
    monkeypatch: pytest.MonkeyPatch, statuses: tuple[int, ...] = ()
) -> tuple[WebhookSender, list[dict]]:
    payloads: list[dict] = []

    def capture_post(url: str, *, json: dict, timeout: int) -> requests.Response:
        assert url in (
            "https://discord.invalid/capture",
            "https://discord.invalid/capture?with_components=true&wait=true",
        )
        payloads.append(copy.deepcopy(json))
        response = requests.Response()
        response.status_code = statuses[len(payloads) - 1] if len(payloads) <= len(statuses) else 204
        response._content = b"local response"
        response.headers["Retry-After"] = "0"
        return response

    monkeypatch.setattr(requests, "post", capture_post)
    return WebhookSender("https://discord.invalid/capture", chunk_messages=True), payloads


@pytest.mark.parametrize("cards", [False, True])
def test_long_fallback_reaches_the_webhook_as_complete_bounded_code_blocks(
    monkeypatch: pytest.MonkeyPatch, cards: bool
) -> None:
    sender, payloads = _captured_webhook(monkeypatch, statuses=(400,) if cards else ())

    new, _, store = _attributed_stress_run(sender, cards=cards)

    # Exact content/order from the pre-fix real-adapter trace, regrouped at the ledger boundary.
    expected = json.loads((Path(__file__).parent / "fixtures/lineup_ledger_fallback.json").read_text())
    assert payloads[int(cards) :] == [{"content": text} for text in expected]
    if cards:
        reference = RecordingSender()
        _attributed_stress_run(reference)
        assert payloads[0] == {"components": reference.components[0], "flags": 1 << 15}
    assert all(len(text) <= 1900 and text.count("```") % 2 == 0 for text in expected)
    _assert_delivered(store, new)


def test_failed_later_chunk_keeps_baseline_and_retries_the_complete_primary_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sender, payloads = _captured_webhook(monkeypatch, statuses=(400, 204, 400))
    new, analysis, store = _attributed_stress_run(sender)
    expected = json.loads((Path(__file__).parent / "fixtures/lineup_ledger_fallback.json").read_text())
    assert payloads[1:] == [{"content": text} for text in expected]
    saved = store.load()[ETR]
    assert saved["undelivered"] is True
    assert saved["last_notified_lineup"] != new
    old_names, new_names = _stress_names("Old", 8, False), _stress_names("New", 8, False)
    assert saved["last_notified_projections"] == dict.fromkeys(old_names + new_names, {"points": 40.0, "minutes": 30.0})
    assert topn_state.load_notification_state()["last_sent_topn_snapshot"] == topn_state.normalize_topn_snapshot(
        analysis
    )

    retry_sender, retry_payloads = _captured_webhook(monkeypatch)
    _notify(
        retry_sender,
        new,
        new,
        cards=False,
        store=store,
        analysis=analysis,
        projections=dict.fromkeys(old_names, (-959.9, 129.5)) | dict.fromkeys(new_names, (1039.9, 129.5)),
        required=new_names[:2],
        ignored=old_names[-2:],
    )

    assert retry_payloads == [{"content": text} for text in expected[:2]]
    _assert_delivered(store, new)
    assert store.load()[ETR]["last_notified_projections"] == dict.fromkeys(
        old_names, {"points": -959.9, "minutes": 129.5}
    ) | dict.fromkeys(new_names, {"points": 1039.9, "minutes": 129.5})


def test_rate_limited_chunk_uses_the_existing_adapter_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    sender, payloads = _captured_webhook(monkeypatch, statuses=(204, 429, 204))

    new, _, store = _attributed_stress_run(sender, cards=False)

    expected = json.loads((Path(__file__).parent / "fixtures/lineup_ledger_fallback.json").read_text())
    assert payloads == [{"content": text} for text in [expected[0], expected[1], expected[1], expected[2]]]
    _assert_delivered(store, new)


def test_oversized_required_players_block_is_reopened_without_losing_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    sender, payloads = _captured_webhook(monkeypatch)
    old = opto(ETR, [lineup_entry(ETR, "Old", "PG", 40.0)])
    new = opto(ETR, [lineup_entry(ETR, "New", "PG", 42.0)])
    required = [f"Required{index:03d}abcdefghijklmnopqrs" for index in range(80)]

    store = _notify(sender, old, new, cards=False, required=required)

    contents = [payload["content"] for payload in payloads]
    assert all(len(text) <= 1900 and text.count("```") % 2 == 0 for text in contents)
    required_rows = [
        line
        for text in contents
        for block in text.split("```text\n")[1:]
        for line in block.split("```", 1)[0].splitlines()
    ]
    assert required_rows == required
    assert sum(text.count("Required players:") for text in contents) == 1
    _assert_delivered(store, new)
