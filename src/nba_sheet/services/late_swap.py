from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from enum import StrEnum
from typing import cast

from nba_sheet.services.implementations.optimizer_positions import assign_slots

FLEX_PRIORITY = ["UTIL", "G", "F", "PG", "SG", "SF", "PF", "C"]  # most → least flexible
HARD_SLOTS = {"PG", "SG", "SF", "PF", "C"}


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
    """Sorts by start time, a player with no known start time counting as the earliest."""
    dt = _tipoff_for_player(player, team_tipoffs)
    return (dt is not None, dt or datetime.min.replace(tzinfo=UTC))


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
    logger.debug("Late-swap players: %s", dbg_rows)


def _can_all_be_seated(players: Sequence[int], fits: list[frozenset[str]], open_slots: list[str]) -> bool:
    counts = {slot: open_slots.count(slot) for slot in open_slots}
    return len(assign_slots({str(i): fits[i] for i in players}, counts)) == len(players)


def _fitting_slots(player: Mapping[str, object], slots: list[str]) -> frozenset[str]:
    primaries = _primaries_for_player(player)
    return frozenset(slot for slot in slots if _can_fill(slot, primaries))


def _filling_order(slots: list[str]) -> list[str]:
    """UTIL, G, F, then the primary positions from C to PG."""
    return [s for s in reversed(slots) if s not in HARD_SLOTS] + [s for s in slots if s in HARD_SLOTS]


def _first_who_can_take(
    slot: str, candidates: list[int], fits: list[frozenset[str]], open_slots: list[str]
) -> int | None:
    """The first of `candidates` who fits `slot` and leaves the rest seatable in `open_slots`."""
    for i in candidates:
        others = [j for j in candidates if j != i]
        if slot in fits[i] and _can_all_be_seated(others, fits, open_slots):
            return i
    return None


def _choose_seating(
    players: Sequence[Mapping[str, object]], team_tipoffs: dict[str, datetime], slots: list[str]
) -> dict[int, str]:
    """Each player's slot by index into `players`; short of them all when they cannot all be seated.

    UTIL, then G, then F, each take the latest starter who fits and leaves the others seatable;
    then C, PF, SF, SG and PG, least flexible first, each take the earliest. Equal start times go
    to whoever comes first in `players`. `slots` is ordered least to most flexible.
    """
    fits = [_fitting_slots(p, slots) for p in players]
    start_times = [_tipoff_key(p, team_tipoffs) for p in players]
    # Both sorts are stable, so equal start times keep the order of `players`.
    earliest = sorted(range(len(players)), key=start_times.__getitem__)
    latest = sorted(range(len(players)), key=start_times.__getitem__, reverse=True)
    order_of_filling = _filling_order(slots)

    seating: dict[int, str] = {}
    for position, slot in enumerate(order_of_filling):
        order = earliest if slot in HARD_SLOTS else latest
        unseated = [i for i in order if i not in seating]
        i = _first_who_can_take(slot, unseated, fits, order_of_filling[position + 1 :])
        if i is None:
            break
        seating[i] = slot
    return seating


def rebalance_for_late_swap[P: Mapping[str, object]](
    lineup: list[P],
    team_tipoffs: dict[str, datetime],
    logger: logging.Logger | None = None,
    *,
    log_mode: LateSwapLogMode | str = LateSwapLogMode.DEFAULT,
) -> list[P]:
    """
    Reassign 'Position' to maximize late-swap flexibility:
      - Latest tipoffs → most-flexible slots (UTIL, then G, then F).
      - Earliest tipoffs → least-flexible slots (primary positions).
    The slots players came in with do not matter, beyond which slots the lineup has.
    Returns a **new list** in the same order; if seating fails, returns the original lineup.
    """
    if not lineup:
        return lineup

    log_mode = _normalize_late_swap_log_mode(log_mode)
    logger = logger or logging.getLogger(__name__)

    try:
        debug_details, _log_position_changes = _late_swap_logging_flags(log_mode)
        # By name, so that equal tipoffs are broken the same way whatever order the lineup came in.
        by_name = sorted(lineup, key=lambda p: str(p.get("Name", "")))

        # Determine target slots (same multiset as current lineup), least→most flexible
        target_slots = _slots_multiset(lineup)
        _log_late_swap_setup_debug(lineup, by_name, target_slots, logger, debug_details)

        seating = _choose_seating(by_name, team_tipoffs, target_slots)
        if len(seating) != len(lineup):
            logger.warning(
                "Late-swap could not seat the lineup; returning original lineup. "
                "Hint: ensure lineup rows include 'Eligible' or 'DK Position'/'YPosition'.",
            )
            return lineup

        slot_of = {id(by_name[i]): slot for i, slot in seating.items()}
        assigned: list[Mapping[str, object]] = [dict(p, Position=slot_of[id(p)]) for p in lineup]
        return _finalize_late_swap(lineup, assigned, logger, log_mode=log_mode)
    except Exception:
        # A bad swap must never lose the lineup: keep the original on any error.
        logger.exception("Late-swap rebalancing failed; returning original lineup.")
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
    # Print BEFORE → AFTER when a slot actually changed
    try:
        _log_late_swap_changes(lineup, assigned, logger, log_position_changes, debug_details)
    except Exception:
        # Change-logging is diagnostic only: never discard a computed swap over it.
        logger.warning("Late-swap change-log failed; returning swapped lineup.", exc_info=True)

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
