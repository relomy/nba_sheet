from __future__ import annotations

import logging
from datetime import datetime, timezone
from enum import Enum
from typing import Dict, List, Optional

FLEX_PRIORITY = ["UTIL", "G", "F", "PG", "SG", "SF", "PF", "C"]  # most → least flexible


class LateSwapLogMode(str, Enum):
    QUIET = "quiet"
    DEFAULT = "default"


def _eligible_positions(eligible_str: str) -> List[str]:
    """
    'PG/SG' → ['PG','SG'] and *derived* flex groups ['G'] or ['F'] are handled at assignment time.
    """
    parts = [p.strip().upper() for p in (eligible_str or "").split("/") if p.strip()]
    return [p for p in parts if p]


def _can_fill(slot: str, primaries: List[str]) -> bool:
    if slot in ("PG", "SG", "SF", "PF", "C"):
        return slot in primaries
    if slot == "G":
        return any(p in ("PG", "SG") for p in primaries)
    if slot == "F":
        return any(p in ("SF", "PF") for p in primaries)
    if slot == "UTIL":
        return True
    return False


def _slots_multiset(lineup: List[Dict[str, object]]) -> List[str]:
    """Derive the exact slot multiset from the current lineup (preserve counts)."""
    counts: Dict[str, int] = {}
    for p in lineup:
        s = str(p.get("Position", "")).upper()
        counts[s] = counts.get(s, 0) + 1
    # Build an ordered list from least→most flexible (so we fill least flexible first)
    least_to_most = list(reversed(FLEX_PRIORITY))
    result: List[str] = []
    for slot in least_to_most:
        n = counts.get(slot, 0)
        result.extend([slot] * n)
    return result


def _tipoff_for_player(player: Dict[str, object], team_tipoffs: Dict[str, datetime]) -> Optional[datetime]:
    team = str(player.get("Team", "")).upper()
    return team_tipoffs.get(team)


def _eligibility_source(player: Dict[str, object]) -> str:
    return str(
        player.get("Eligible") or player.get("DK Position") or player.get("YPosition") or player.get("Position") or ""
    )


def _primaries_for_player(player: Dict[str, object]) -> List[str]:
    # Use true eligibility first; fall back to current slot as last resort.
    return _eligible_positions(_eligibility_source(player))


def _tipoff_key(player: Dict[str, object], team_tipoffs: Dict[str, datetime]) -> tuple[bool, datetime]:
    dt = _tipoff_for_player(player, team_tipoffs)
    return (dt is None, dt or datetime.min.replace(tzinfo=timezone.utc))


def _same_tipoff_swap_blocked(
    slot: str,
    player: Dict[str, object],
    origin_by_slot: Dict[str, tuple[str, Optional[datetime]]],
    team_tipoffs: Dict[str, datetime],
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
    lineup: List[Dict[str, object]],
    team_tipoffs: Dict[str, datetime],
) -> Dict[str, tuple[str, Optional[datetime]]]:
    origin: Dict[str, tuple[str, Optional[datetime]]] = {}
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


def rebalance_for_late_swap(
    lineup: List[Dict[str, object]],
    team_tipoffs: Dict[str, datetime],
    logger: Optional[logging.Logger] = None,
    *,
    log_mode: LateSwapLogMode | str = LateSwapLogMode.DEFAULT,
) -> List[Dict[str, object]]:
    """
    Reassign 'Position' to maximize late-swap flexibility:
      - Earliest tipoffs → least-flexible slots (primary positions).
      - Latest tipoffs → most-flexible slots (UTIL/G/F).
    Returns a **new list**; if assignment fails, returns the original lineup.
    """
    if not lineup:
        return lineup

    log_mode = _normalize_late_swap_log_mode(log_mode)

    try:
        debug_details, log_position_changes = _late_swap_logging_flags(log_mode)
        # Sort players by tipoff ascending; unknown tipoff treated as early (conservative).
        players_sorted = sorted(lineup, key=lambda p: _tipoff_key(p, team_tipoffs))

        # Determine target slots (same multiset as current lineup), least→most flexible
        target_slots = _slots_multiset(lineup)

        logger = logger or logging.getLogger(__name__)
        if debug_details and logger.isEnabledFor(logging.DEBUG):
            missing_elig = [str(p.get("Name", "")) for p in lineup if not _eligibility_source(p)]
            if missing_elig:
                logger.debug("Late-swap: missing eligibility for players: %s", missing_elig)
        if debug_details and logger.isEnabledFor(logging.DEBUG):
            logger.debug("Late-swap target slots (least→most flexible): %s", target_slots)
            dbg_rows = []
            for p in players_sorted:
                dbg_rows.append(
                    {
                        "Name": p.get("Name"),
                        "Team": p.get("Team"),
                        "Current": p.get("Position"),
                        "Eligible": _eligibility_source(p),
                        "TipET": p.get("Tipoff (ET)"),
                    }
                )
            logger.debug("Late-swap player order (earliest→latest): %s", dbg_rows)

        origin_by_slot = _slot_origin_info(lineup, team_tipoffs)
        assigned: List[Dict[str, object]] = []
        used = [False] * len(players_sorted)

        hard_slots = {"PG", "SG", "SF", "PF", "C"}
        slot_counts: Dict[str, int] = {}
        for slot in target_slots:
            if slot in hard_slots:
                slot_counts[slot] = slot_counts.get(slot, 0) + 1
        eligible_by_slot: Dict[str, List[int]] = {s: [] for s in hard_slots}
        for i, player in enumerate(players_sorted):
            primaries = _primaries_for_player(player)
            for slot in hard_slots:
                if slot in primaries:
                    eligible_by_slot[slot].append(i)

        infeasible_slots = [
            slot
            for slot, required in slot_counts.items()
            if required > 0 and len(eligible_by_slot.get(slot, [])) < required
        ]
        if infeasible_slots:
            if logger.isEnabledFor(logging.WARNING):
                logger.warning(
                    "Late-swap infeasible: slot eligibility counts %s",
                    {slot: (len(eligible_by_slot.get(slot, [])), slot_counts[slot]) for slot in infeasible_slots},
                )
            return lineup

        tight_slots = [
            slot
            for slot, required in slot_counts.items()
            if required > 0 and len(eligible_by_slot.get(slot, [])) == required
        ]

        if debug_details and logger.isEnabledFor(logging.DEBUG) and tight_slots:
            logger.debug(
                "Late-swap tight slots detected: %s",
                {s: len(eligible_by_slot[s]) for s in tight_slots},
            )

        locked_players: set[int] = set()
        if tight_slots:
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

        if assigned:
            for slot in {str(p.get("Position", "")) for p in assigned if p.get("Position")}:
                remove_count = sum(1 for p in assigned if str(p.get("Position", "")) == slot)
                for _ in range(remove_count):
                    target_slots.remove(slot)

        # Scarcity-aware ordering across remaining slots, including flex (G/F/UTIL)
        remaining_slots = target_slots[:]
        if remaining_slots:
            eligible_counts: Dict[str, int] = {}
            for slot in set(remaining_slots):
                count = 0
                for i, player in enumerate(players_sorted):
                    if used[i]:
                        continue
                    primaries = _primaries_for_player(player)
                    if _can_fill(slot, primaries):
                        count += 1
                eligible_counts[slot] = count
            remaining_slots.sort(key=lambda s: (eligible_counts.get(s, 0), -FLEX_PRIORITY.index(s)))
            target_slots = remaining_slots

        # Greedy assignment: walk players in *earliest first* order and fill least-flex slots first
        allow_same_tipoff_swaps = False
        for slot in target_slots:
            placed = False
            for i, player in enumerate(players_sorted):
                if used[i]:
                    continue
                if _same_tipoff_swap_blocked(
                    slot,
                    player,
                    origin_by_slot,
                    team_tipoffs,
                    allow_same_tipoff_swaps,
                ):
                    continue
                primaries = _primaries_for_player(player)
                if not primaries:
                    continue
                if _can_fill(slot, primaries):
                    # copy and set the new slot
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
                break
        else:
            # Greedy assignment succeeded; return assigned lineup.
            return _finalize_late_swap(
                lineup,
                assigned,
                logger,
                log_mode=log_mode,
            )

        # Fallback: choose the most constrained eligible player per slot, tie-break by earliest tipoff.
        locked_positions = {str(p.get("Position", "")) for p in assigned if p.get("Position")}
        for allow_same_tipoff_swaps in (False, True):
            if assigned:
                assigned = assigned[:]
                used = used[:]
                remaining_slots = target_slots[:]
                for slot in locked_positions:
                    remove_count = sum(1 for p in assigned if p["Position"] == slot)
                    for _ in range(remove_count):
                        if slot in remaining_slots:
                            remaining_slots.remove(slot)
            else:
                assigned = []
                used = [False] * len(players_sorted)
                remaining_slots = target_slots
            failed = False
            for slot in remaining_slots:
                candidates = []
                for i, player in enumerate(players_sorted):
                    if used[i]:
                        continue
                    if _same_tipoff_swap_blocked(
                        slot,
                        player,
                        origin_by_slot,
                        team_tipoffs,
                        allow_same_tipoff_swaps,
                    ):
                        continue
                    primaries = _primaries_for_player(player)
                    if not primaries:
                        continue
                    if _can_fill(slot, primaries):
                        candidates.append((i, player, primaries))
                if not candidates:
                    failed = True
                    break
                i, player, primaries = min(
                    candidates,
                    key=lambda c: (
                        len(c[2]),
                        _tipoff_for_player(c[1], team_tipoffs) or datetime.min.replace(tzinfo=timezone.utc),
                    ),
                )
                new_p = dict(player)
                new_p["Position"] = slot
                assigned.append(new_p)
                used[i] = True
            if not failed:
                if allow_same_tipoff_swaps and debug_details and logger.isEnabledFor(logging.DEBUG):
                    logger.debug("Late-swap fallback allowed same-tipoff swaps to complete assignment.")
                return _finalize_late_swap(
                    lineup,
                    assigned,
                    logger,
                    log_mode=log_mode,
                )

        if logger.isEnabledFor(logging.WARNING):
            logger.warning(
                "Late-swap constrained fallback failed; returning original lineup. "
                "Hint: ensure lineup rows include 'Eligible' or 'DK Position'/'YPosition'.",
            )
        return lineup
    except Exception as e:
        logger = logger or logging.getLogger(__name__)
        logger.error(
            "Late-swap rebalancing failed with exception: %s; returning original lineup.",
            e,
        )
        return lineup


def _finalize_late_swap(
    lineup: List[Dict[str, object]],
    assigned: List[Dict[str, object]],
    logger: Optional[logging.Logger],
    *,
    log_mode: LateSwapLogMode | str = LateSwapLogMode.DEFAULT,
) -> List[Dict[str, object]]:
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
    except Exception as ex:
        logger.warning("Late-swap change-log failed: %s", ex)

    return assigned
