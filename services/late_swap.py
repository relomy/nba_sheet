from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Dict, List, Optional

FLEX_PRIORITY = ["UTIL", "G", "F", "PG", "SG", "SF", "PF", "C"]  # most → least flexible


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


def _tipoff_for_player(
    player: Dict[str, object], team_tipoffs: Dict[str, datetime]
) -> Optional[datetime]:
    team = str(player.get("Team", "")).upper()
    return team_tipoffs.get(team)


def _primaries_for_player(player: Dict[str, object]) -> List[str]:
    # Use true eligibility first; fall back to current slot as last resort.
    elig_src = (
        player.get("Eligible")
        or player.get("DK Position")
        or player.get("YPosition")
        or player.get("Position")
        or ""
    )
    return _eligible_positions(str(elig_src))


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


def rebalance_for_late_swap(
    lineup: List[Dict[str, object]],
    team_tipoffs: Dict[str, datetime],
    logger: Optional[logging.Logger] = None,
) -> List[Dict[str, object]]:
    """
    Reassign 'Position' to maximize late-swap flexibility:
      - Earliest tipoffs → least-flexible slots (primary positions).
      - Latest tipoffs → most-flexible slots (UTIL/G/F).
    Returns a **new list**; if assignment fails, returns the original lineup.
    """
    if not lineup:
        return lineup

    try:
        # Sort players by tipoff ascending; unknown tipoff treated as early (conservative).
        def key_fn(p: Dict[str, object]):
            dt = _tipoff_for_player(p, team_tipoffs)
            return (dt is None, dt or datetime.min.replace(tzinfo=timezone.utc))

        players_sorted = sorted(lineup, key=key_fn)

        # Determine target slots (same multiset as current lineup), least→most flexible
        target_slots = _slots_multiset(lineup)

        logger = logging.getLogger(__name__)
        if logger.isEnabledFor(logging.DEBUG):
            missing_elig = [
                str(p.get("Name", ""))
                for p in lineup
                if not (
                    p.get("Eligible")
                    or p.get("DK Position")
                    or p.get("YPosition")
                    or p.get("Position")
                )
            ]
            if missing_elig:
                logger.debug(
                    "Late-swap: missing eligibility for players: %s", missing_elig
                )
        if logger.isEnabledFor(logging.DEBUG):
            logger.debug(
                "Late-swap target slots (least→most flexible): %s", target_slots
            )
            dbg_rows = []
            for p in players_sorted:
                dbg_rows.append(
                    {
                        "Name": p.get("Name"),
                        "Team": p.get("Team"),
                        "Current": p.get("Position"),
                        "Eligible": p.get("Eligible")
                        or p.get("DK Position")
                        or p.get("YPosition")
                        or p.get("Position"),
                        "TipET": p.get("Tipoff (ET)"),
                    }
                )
            logger.debug("Late-swap player order (earliest→latest): %s", dbg_rows)

        origin_by_slot = _slot_origin_info(lineup, team_tipoffs)
        assigned: List[Dict[str, object]] = []
        used = [False] * len(players_sorted)

        # Greedy assignment: walk players in *earliest first* order and fill least-flex slots first
        allow_same_tipoff_swaps = False
        for slot in target_slots:
            placed = False
            for i, player in enumerate(players_sorted):
                if used[i]:
                    continue
                if not allow_same_tipoff_swaps:
                    origin = origin_by_slot.get(slot)
                    if origin:
                        origin_name, origin_tip = origin
                        cand_tip = _tipoff_for_player(player, team_tipoffs)
                        if (
                            origin_tip
                            and cand_tip
                            and cand_tip == origin_tip
                            and str(player.get("Name", "")) != origin_name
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
            return _finalize_late_swap(lineup, assigned, logger)

        # Fallback: choose the most constrained eligible player per slot, tie-break by earliest tipoff.
        assigned = []
        used = [False] * len(players_sorted)
        for allow_same_tipoff_swaps in (False, True):
            assigned = []
            used = [False] * len(players_sorted)
            failed = False
            for slot in target_slots:
                candidates = []
                for i, player in enumerate(players_sorted):
                    if used[i]:
                        continue
                    if not allow_same_tipoff_swaps:
                        origin = origin_by_slot.get(slot)
                        if origin:
                            origin_name, origin_tip = origin
                            cand_tip = _tipoff_for_player(player, team_tipoffs)
                            if (
                                origin_tip
                                and cand_tip
                                and cand_tip == origin_tip
                                and str(player.get("Name", "")) != origin_name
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
                        _tipoff_for_player(c[1], team_tipoffs)
                        or datetime.min.replace(tzinfo=timezone.utc),
                    ),
                )
                new_p = dict(player)
                new_p["Position"] = slot
                assigned.append(new_p)
                used[i] = True
            if not failed:
                if allow_same_tipoff_swaps and logger.isEnabledFor(logging.DEBUG):
                    logger.debug(
                        "Late-swap fallback allowed same-tipoff swaps to complete assignment."
                    )
                return _finalize_late_swap(lineup, assigned, logger)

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
) -> List[Dict[str, object]]:
    if logger is None:
        logger = logging.getLogger(__name__)
    # Sanity check
    if len(assigned) != len(lineup):
        logger.warning("Late-swap assignment incomplete; returning original lineup.")
        return lineup

    # Sanity check passed; print BEFORE → AFTER when a slot actually changed
    try:
        before_by_name = {
            str(p.get("Name")): str(p.get("Position", "")) for p in lineup
        }
        any_changes = False
        for p in assigned:
            name = str(p.get("Name"))
            before = before_by_name.get(name, "")
            after = str(p.get("Position", ""))
            if before and after and before != after:
                any_changes = True
                logger.info(
                    "Late-swap: %s  %s → %s  (Team=%s, Tipoff=%s, Eligible=%s)",
                    name,
                    before,
                    after,
                    str(p.get("Team", "")),
                    str(p.get("Tipoff (ET)", "")),
                    str(
                        p.get("Eligible")
                        or p.get("DK Position")
                        or p.get("YPosition")
                        or p.get("Position")
                        or ""
                    ),
                )
        if not any_changes and logger.isEnabledFor(logging.DEBUG):
            logger.debug("Late-swap: no position changes.")
    except Exception as ex:
        logger.warning("Late-swap change-log failed: %s", ex)

    return assigned
