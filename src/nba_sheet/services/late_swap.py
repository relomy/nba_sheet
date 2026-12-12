from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from enum import StrEnum
from typing import cast

FLEX_PRIORITY = ["UTIL", "G", "F", "PG", "SG", "SF", "PF", "C"]  # most → least flexible
HARD_SLOTS = {"PG", "SG", "SF", "PF", "C"}

# What the pure lineup computation can raise on malformed player rows; on any of these the original
# lineup is kept and the failure logged.
_LATE_SWAP_ERRORS = (KeyError, IndexError, TypeError, ValueError, AttributeError)


class LateSwapLogMode(StrEnum):
    QUIET = "quiet"
    DEFAULT = "default"


def _eligible_positions(eligible_str: str) -> list[str]:
    """
    'PG/SG' → ['PG','SG'] and *derived* flex groups ['G'] or ['F'] are handled at assignment time.
    """
    parts = [p.strip().upper() for p in (eligible_str or "").split("/") if p.strip()]
    return [p for p in parts if p]


def _can_fill(slot: str, primaries: list[str]) -> bool:
    if slot in ("PG", "SG", "SF", "PF", "C"):
        return slot in primaries
    if slot == "G":
        return any(p in ("PG", "SG") for p in primaries)
    if slot == "F":
        return any(p in ("SF", "PF") for p in primaries)
    return slot == "UTIL"


def _slots_multiset(lineup: Sequence[Mapping[str, object]]) -> list[str]:
    """Derive the exact slot multiset from the current lineup (preserve counts)."""
    counts: dict[str, int] = {}
    for p in lineup:
        s = str(p.get("Position", "")).upper()
        counts[s] = counts.get(s, 0) + 1
    # Build an ordered list from least→most flexible (so we fill least flexible first)
    least_to_most = list(reversed(FLEX_PRIORITY))
    result: list[str] = []
    for slot in least_to_most:
        n = counts.get(slot, 0)
        result.extend([slot] * n)
    return result


def _tipoff_for_player(player: Mapping[str, object], team_tipoffs: dict[str, datetime]) -> datetime | None:
    team = str(player.get("Team", "")).upper()
    return team_tipoffs.get(team)


def _eligibility_source(player: Mapping[str, object]) -> str:
    return str(
        player.get("Eligible") or player.get("DK Position") or player.get("YPosition") or player.get("Position") or ""
    )


def _primaries_for_player(player: Mapping[str, object]) -> list[str]:
    # Use true eligibility first; fall back to current slot as last resort.
    return _eligible_positions(_eligibility_source(player))


def _tipoff_key(player: Mapping[str, object], team_tipoffs: dict[str, datetime]) -> tuple[bool, datetime]:
    dt = _tipoff_for_player(player, team_tipoffs)
    return (dt is None, dt or datetime.min.replace(tzinfo=UTC))


def _same_tipoff_swap_blocked(
    slot: str,
    player: Mapping[str, object],
    origin_by_slot: dict[str, tuple[str, datetime | None]],
    team_tipoffs: dict[str, datetime],
    allow_same_tipoff_swaps: bool,
) -> bool:
    if allow_same_tipoff_swaps:
        return False
    origin = origin_by_slot.get(slot)
    if not origin:
        return False
    origin_name, origin_tip = origin
    cand_tip = _tipoff_for_player(player, team_tipoffs)
    return bool(origin_tip and cand_tip and cand_tip == origin_tip and str(player.get("Name", "")) != origin_name)


def _slot_origin_info(
    lineup: Sequence[Mapping[str, object]],
    team_tipoffs: dict[str, datetime],
) -> dict[str, tuple[str, datetime | None]]:
    origin: dict[str, tuple[str, datetime | None]] = {}
    for p in lineup:
        slot = str(p.get("Position", "")).upper()
        if slot and slot not in origin:
            origin[slot] = (str(p.get("Name", "")), _tipoff_for_player(p, team_tipoffs))
    return origin


def _late_swap_logging_flags(mode: LateSwapLogMode) -> tuple[bool, bool]:
    if mode is LateSwapLogMode.QUIET:
        return False, False
    return True, True


def _normalize_late_swap_log_mode(log_mode: LateSwapLogMode | str) -> LateSwapLogMode:
    if isinstance(log_mode, LateSwapLogMode):
        return log_mode
    return LateSwapLogMode(log_mode)


def _log_late_swap_setup_debug(
    lineup: Sequence[Mapping[str, object]],
    players_sorted: Sequence[Mapping[str, object]],
    target_slots: list[str],
    logger: logging.Logger,
    debug_details: bool,
) -> None:
    if not (debug_details and logger.isEnabledFor(logging.DEBUG)):
        return
    missing_elig = [str(p.get("Name", "")) for p in lineup if not _eligibility_source(p)]
    if missing_elig:
        logger.debug("Late-swap: missing eligibility for players: %s", missing_elig)
    logger.debug("Late-swap target slots (least→most flexible): %s", target_slots)
    dbg_rows = [
        {
            "Name": p.get("Name"),
            "Team": p.get("Team"),
            "Current": p.get("Position"),
            "Eligible": _eligibility_source(p),
            "TipET": p.get("Tipoff (ET)"),
        }
        for p in players_sorted
    ]
    logger.debug("Late-swap player order (earliest→latest): %s", dbg_rows)


def _eligible_indices_by_hard_slot(players_sorted: Sequence[Mapping[str, object]]) -> dict[str, list[int]]:
    eligible_by_slot: dict[str, list[int]] = {s: [] for s in HARD_SLOTS}
    for i, player in enumerate(players_sorted):
        primaries = _primaries_for_player(player)
        for slot in HARD_SLOTS:
            if slot in primaries:
                eligible_by_slot[slot].append(i)
    return eligible_by_slot


def _hard_slot_counts(target_slots: list[str]) -> dict[str, int]:
    slot_counts: dict[str, int] = {}
    for slot in target_slots:
        if slot in HARD_SLOTS:
            slot_counts[slot] = slot_counts.get(slot, 0) + 1
    return slot_counts


def _infeasible_slots(slot_counts: dict[str, int], eligible_by_slot: dict[str, list[int]]) -> list[str]:
    return [
        slot
        for slot, required in slot_counts.items()
        if required > 0 and len(eligible_by_slot.get(slot, [])) < required
    ]


def _find_tight_slots(slot_counts: dict[str, int], eligible_by_slot: dict[str, list[int]]) -> list[str]:
    return [
        slot
        for slot, required in slot_counts.items()
        if required > 0 and len(eligible_by_slot.get(slot, [])) == required
    ]


def _lock_players_into_tight_slots(
    tight_slots: list[str],
    slot_counts: dict[str, int],
    eligible_by_slot: dict[str, list[int]],
    players_sorted: Sequence[Mapping[str, object]],
    logger: logging.Logger,
    debug_details: bool,
) -> tuple[list[Mapping[str, object]], list[bool]]:
    assigned: list[Mapping[str, object]] = []
    used = [False] * len(players_sorted)
    locked_players: set[int] = set()

    for slot in sorted(tight_slots, key=lambda s: (len(eligible_by_slot[s]), s)):
        required = slot_counts.get(slot, 0)
        candidates = [i for i in eligible_by_slot.get(slot, []) if i not in locked_players]
        if len(candidates) == required:
            for i in candidates:
                new_p = dict(players_sorted[i])
                new_p["Position"] = slot
                assigned.append(new_p)
                used[i] = True
                locked_players.add(i)
        elif debug_details and logger.isEnabledFor(logging.DEBUG):
            logger.debug(
                "Late-swap tight slot %s not locked; needed %d, available %d after locks.",
                slot,
                required,
                len(candidates),
            )

    return assigned, used


def _remove_assigned_slots(target_slots: list[str], assigned: list[Mapping[str, object]]) -> list[str]:
    remaining_slots = target_slots[:]
    if assigned:
        for slot in {str(p.get("Position", "")) for p in assigned if p.get("Position")}:
            remove_count = sum(1 for p in assigned if str(p.get("Position", "")) == slot)
            for _ in range(remove_count):
                remaining_slots.remove(slot)
    return remaining_slots


def _lock_tight_slots(
    target_slots: list[str],
    slot_counts: dict[str, int],
    eligible_by_slot: dict[str, list[int]],
    players_sorted: Sequence[Mapping[str, object]],
    logger: logging.Logger,
    debug_details: bool,
) -> tuple[list[Mapping[str, object]], list[bool], list[str]]:
    """Lock players into slots whose eligible-candidate count exactly matches demand."""
    tight_slots = _find_tight_slots(slot_counts, eligible_by_slot)

    if debug_details and logger.isEnabledFor(logging.DEBUG) and tight_slots:
        logger.debug(
            "Late-swap tight slots detected: %s",
            {s: len(eligible_by_slot[s]) for s in tight_slots},
        )

    assigned, used = _lock_players_into_tight_slots(
        tight_slots, slot_counts, eligible_by_slot, players_sorted, logger, debug_details
    )
    remaining_slots = _remove_assigned_slots(target_slots, assigned)

    return assigned, used, remaining_slots


def _order_by_scarcity(
    remaining_slots: list[str],
    players_sorted: Sequence[Mapping[str, object]],
    used: list[bool],
) -> list[str]:
    if not remaining_slots:
        return remaining_slots
    eligible_counts: dict[str, int] = {}
    for slot in set(remaining_slots):
        count = 0
        for i, player in enumerate(players_sorted):
            if used[i]:
                continue
            if _can_fill(slot, _primaries_for_player(player)):
                count += 1
        eligible_counts[slot] = count
    ordered = remaining_slots[:]
    ordered.sort(key=lambda s: (eligible_counts.get(s, 0), -FLEX_PRIORITY.index(s)))
    return ordered


def _greedy_fill(
    target_slots: list[str],
    players_sorted: Sequence[Mapping[str, object]],
    used: list[bool],
    assigned: list[Mapping[str, object]],
    origin_by_slot: dict[str, tuple[str, datetime | None]],
    team_tipoffs: dict[str, datetime],
    logger: logging.Logger,
) -> str | None:
    """Attempt greedy earliest-first assignment. Returns the failing slot, or None on success."""
    for slot in target_slots:
        placed = False
        for i, player in enumerate(players_sorted):
            if used[i]:
                continue
            if _same_tipoff_swap_blocked(slot, player, origin_by_slot, team_tipoffs, False):
                continue
            primaries = _primaries_for_player(player)
            if not primaries:
                continue
            if _can_fill(slot, primaries):
                new_p = dict(player)
                new_p["Position"] = slot
                assigned.append(new_p)
                used[i] = True
                placed = True
                break
        if not placed:
            if logger.isEnabledFor(logging.WARNING):
                logger.warning(
                    "Late-swap greedy assignment failed at slot %s; attempting constrained fallback.",
                    slot,
                )
            return slot
    return None


def _constrained_candidates(
    slot: str,
    players_sorted: Sequence[Mapping[str, object]],
    used: list[bool],
    origin_by_slot: dict[str, tuple[str, datetime | None]],
    team_tipoffs: dict[str, datetime],
    allow_same_tipoff_swaps: bool,
) -> list[tuple[int, Mapping[str, object], list[str]]]:
    candidates = []
    for i, player in enumerate(players_sorted):
        if used[i]:
            continue
        if _same_tipoff_swap_blocked(slot, player, origin_by_slot, team_tipoffs, allow_same_tipoff_swaps):
            continue
        primaries = _primaries_for_player(player)
        if not primaries:
            continue
        if _can_fill(slot, primaries):
            candidates.append((i, player, primaries))
    return candidates


def _fill_remaining_constrained(
    remaining_slots: list[str],
    players_sorted: Sequence[Mapping[str, object]],
    assigned: list[Mapping[str, object]],
    used: list[bool],
    origin_by_slot: dict[str, tuple[str, datetime | None]],
    team_tipoffs: dict[str, datetime],
    allow_same_tipoff_swaps: bool,
) -> bool:
    """Fill each slot with the most-constrained eligible candidate. Returns True on failure."""
    for slot in remaining_slots:
        candidates = _constrained_candidates(
            slot, players_sorted, used, origin_by_slot, team_tipoffs, allow_same_tipoff_swaps
        )
        if not candidates:
            return True
        i, player, _primaries = min(
            candidates,
            key=lambda c: (
                len(c[2]),
                _tipoff_for_player(c[1], team_tipoffs) or datetime.min.replace(tzinfo=UTC),
            ),
        )
        new_p = dict(player)
        new_p["Position"] = slot
        assigned.append(new_p)
        used[i] = True
    return False


def _reset_fallback_state(
    target_slots: list[str],
    assigned: list[Mapping[str, object]],
    used: list[bool],
    players_sorted: Sequence[Mapping[str, object]],
    locked_positions: set[str],
) -> tuple[list[Mapping[str, object]], list[bool], list[str]]:
    if not assigned:
        return [], [False] * len(players_sorted), target_slots

    assigned = assigned[:]
    used = used[:]
    remaining_slots = target_slots[:]
    for slot in locked_positions:
        remove_count = sum(1 for p in assigned if p["Position"] == slot)
        for _ in range(remove_count):
            if slot in remaining_slots:
                remaining_slots.remove(slot)
    return assigned, used, remaining_slots


def _constrained_fallback(
    target_slots: list[str],
    players_sorted: Sequence[Mapping[str, object]],
    assigned: list[Mapping[str, object]],
    used: list[bool],
    origin_by_slot: dict[str, tuple[str, datetime | None]],
    team_tipoffs: dict[str, datetime],
    logger: logging.Logger,
    debug_details: bool,
) -> list[Mapping[str, object]] | None:
    """Choose the most-constrained eligible player per slot, tie-break by earliest tipoff."""
    locked_positions = {str(p.get("Position", "")) for p in assigned if p.get("Position")}
    for allow_same_tipoff_swaps in (False, True):
        assigned, used, remaining_slots = _reset_fallback_state(
            target_slots, assigned, used, players_sorted, locked_positions
        )

        failed = _fill_remaining_constrained(
            remaining_slots, players_sorted, assigned, used, origin_by_slot, team_tipoffs, allow_same_tipoff_swaps
        )

        if not failed:
            if allow_same_tipoff_swaps and debug_details and logger.isEnabledFor(logging.DEBUG):
                logger.debug("Late-swap fallback allowed same-tipoff swaps to complete assignment.")
            return assigned

    return None


def _warn_infeasible(logger, infeasible_slots, eligible_by_slot, slot_counts) -> None:
    if logger.isEnabledFor(logging.WARNING):
        logger.warning(
            "Late-swap infeasible: slot eligibility counts %s",
            {slot: (len(eligible_by_slot.get(slot, [])), slot_counts[slot]) for slot in infeasible_slots},
        )


def _warn_fallback_failed(logger) -> None:
    if logger.isEnabledFor(logging.WARNING):
        logger.warning(
            "Late-swap constrained fallback failed; returning original lineup. "
            "Hint: ensure lineup rows include 'Eligible' or 'DK Position'/'YPosition'.",
        )


def rebalance_for_late_swap[P: Mapping[str, object]](
    lineup: list[P],
    team_tipoffs: dict[str, datetime],
    logger: logging.Logger | None = None,
    *,
    log_mode: LateSwapLogMode | str = LateSwapLogMode.DEFAULT,
) -> list[P]:
    """
    Reassign 'Position' to maximize late-swap flexibility:
      - Earliest tipoffs → least-flexible slots (primary positions).
      - Latest tipoffs → most-flexible slots (UTIL/G/F).
    Returns a **new list**; if assignment fails, returns the original lineup.
    """
    if not lineup:
        return lineup

    log_mode = _normalize_late_swap_log_mode(log_mode)
    logger = logger or logging.getLogger(__name__)

    try:
        debug_details, _log_position_changes = _late_swap_logging_flags(log_mode)
        # Sort players by tipoff ascending; unknown tipoff treated as early (conservative).
        players_sorted = sorted(lineup, key=lambda p: _tipoff_key(p, team_tipoffs))

        # Determine target slots (same multiset as current lineup), least→most flexible
        target_slots = _slots_multiset(lineup)
        _log_late_swap_setup_debug(lineup, players_sorted, target_slots, logger, debug_details)

        origin_by_slot = _slot_origin_info(lineup, team_tipoffs)

        slot_counts = _hard_slot_counts(target_slots)
        eligible_by_slot = _eligible_indices_by_hard_slot(players_sorted)

        infeasible_slots = _infeasible_slots(slot_counts, eligible_by_slot)
        if infeasible_slots:
            _warn_infeasible(logger, infeasible_slots, eligible_by_slot, slot_counts)
            return lineup

        locked_assigned, used, remaining_slots = _lock_tight_slots(
            target_slots, slot_counts, eligible_by_slot, players_sorted, logger, debug_details
        )

        # Scarcity-aware ordering across remaining slots, including flex (G/F/UTIL)
        ordered_slots = _order_by_scarcity(remaining_slots, players_sorted, used)

        assigned = locked_assigned[:]
        failing_slot = _greedy_fill(ordered_slots, players_sorted, used, assigned, origin_by_slot, team_tipoffs, logger)
        if failing_slot is None:
            return _finalize_late_swap(lineup, assigned, logger, log_mode=log_mode)

        fallback_assigned = _constrained_fallback(
            ordered_slots, players_sorted, assigned, used, origin_by_slot, team_tipoffs, logger, debug_details
        )
        if fallback_assigned is not None:
            return _finalize_late_swap(lineup, fallback_assigned, logger, log_mode=log_mode)

        _warn_fallback_failed(logger)
        return lineup
    except _LATE_SWAP_ERRORS as e:
        logger = logger or logging.getLogger(__name__)
        logger.error(
            "Late-swap rebalancing failed with exception: %s; returning original lineup.",
            e,
        )
        return lineup


def _finalize_late_swap[P: Mapping[str, object]](
    lineup: list[P],
    assigned: list[Mapping[str, object]],
    logger: logging.Logger | None,
    *,
    log_mode: LateSwapLogMode | str = LateSwapLogMode.DEFAULT,
) -> list[P]:
    if logger is None:
        logger = logging.getLogger(__name__)
    log_mode = _normalize_late_swap_log_mode(log_mode)
    debug_details, log_position_changes = _late_swap_logging_flags(log_mode)
    # Sanity check
    if len(assigned) != len(lineup):
        logger.warning("Late-swap assignment incomplete; returning original lineup.")
        return lineup

    # Sanity check passed; print BEFORE → AFTER when a slot actually changed
    try:
        _log_late_swap_changes(lineup, assigned, logger, log_position_changes, debug_details)
    except _LATE_SWAP_ERRORS as ex:
        logger.warning("Late-swap change-log failed: %s", ex)

    # ``assigned`` holds copies of the lineup's own players with only "Position" reassigned.
    return cast(list[P], assigned)


def _log_late_swap_changes(
    lineup: Sequence[Mapping[str, object]],
    assigned: list[Mapping[str, object]],
    logger: logging.Logger,
    log_position_changes: bool,
    debug_details: bool,
) -> None:
    before_by_name = {str(p.get("Name")): str(p.get("Position", "")) for p in lineup}
    any_changes = False
    for p in assigned:
        name = str(p.get("Name"))
        before = before_by_name.get(name, "")
        after = str(p.get("Position", ""))
        if before and after and before != after:
            any_changes = True
            if log_position_changes:
                logger.info(
                    "Late-swap: %s  %s → %s  (Team=%s, Tipoff=%s, Eligible=%s)",
                    name,
                    before,
                    after,
                    str(p.get("Team", "")),
                    str(p.get("Tipoff (ET)", "")),
                    _eligibility_source(p),
                )
    if not any_changes and debug_details and logger.isEnabledFor(logging.DEBUG):
        logger.debug("Late-swap: no position changes.")
