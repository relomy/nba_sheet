from __future__ import annotations

import logging
from typing import Any, Callable, Dict, NamedTuple, Tuple


class PipelineDeps(NamedTuple):
    """Callable bundle used to assemble pipeline behavior."""
    setup_services_and_config: Callable[[bool], Dict[str, Any]]
    check_update_conditions: Callable[[Dict[str, Any]], bool]
    fetch_etr_data: Callable[[Dict[str, Any]], Tuple[Any, Any, bool, Any]]
    fetch_flabs_data: Callable[[Dict[str, Any]], Tuple[Any, Any]]
    get_schedule_data: Callable[[Dict[str, Any]], Tuple[Dict[str, Any], Dict[str, Any]]]
    enrich_with_schedule: Callable[
        [Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any]], None
    ]
    write_etr_sheet: Callable[[Any, Dict[str, Any], bool, bool, bool], None]
    process_flabs_projections: Callable[
        [
            Dict[str, Any],
            Dict[str, Any],
            Dict[str, Any],
            bool,
            Dict[str, Any],
            Dict[str, Any],
        ],
        Dict[str, Any],
    ]
    write_flabs_sheet: Callable[[Any, Dict[str, Any]], None]
    create_combined_projections: Callable[
        [Dict[str, Any], Dict[str, Any]], Tuple[Any, Dict[str, Any]]
    ]
    write_combined_sheet: Callable[[Any, Any], None]
    optimize_lineups: Callable[
        [
            Dict[str, Any],
            Dict[str, Any],
            Dict[str, Any],
            bool,
            Dict[str, Any],
            Dict[str, Any],
            Dict[str, Any],
        ],
        Dict[str, Any],
    ]
    handle_notifications_and_changes: Callable[
        [
            Dict[str, Any],
            Any,
            list[str],
            list[str],
            list[str],
            bool,
            Dict[str, Any],
            Dict[str, bool],
            bool,
            Any,
            Any,
        ],
        None,
    ]
    write_final_outputs: Callable[[Any, Dict[str, Any], list[str], list[str]], None]
    write_last_updated: Callable[[str, Any, Any, Any, Any], None]


def run_pipeline(
    deps: PipelineDeps, force_update: bool, last_updated_file: str
) -> None:
    """Run the lineup pipeline once using the provided dependency callables."""
    logger = logging.getLogger(__name__)
    setup_data = deps.setup_services_and_config(force_update)
    if not setup_data:
        return

    if not deps.check_update_conditions(setup_data):
        return

    data_dict, etr_all_dict, etr_data_available, last_updated_on_etr = (
        deps.fetch_etr_data(setup_data)
    )
    flabs_dict, flabs_created_dt = deps.fetch_flabs_data(setup_data)

    team_tipoffs, team_matchups = deps.get_schedule_data(setup_data)
    deps.enrich_with_schedule(data_dict, flabs_dict, team_tipoffs, team_matchups)

    deps.write_etr_sheet(
        setup_data["sheet"],
        data_dict,
        setup_data["etr_changed"],
        force_update,
        setup_data["constraints_changed"],
    )

    flabs_available = bool(flabs_dict)
    if flabs_available:
        flabs_dict = deps.process_flabs_projections(
            flabs_dict,
            data_dict,
            etr_all_dict,
            etr_data_available,
            team_tipoffs,
            team_matchups,
        )
        deps.write_flabs_sheet(setup_data["sheet"], flabs_dict)
        flabs_available = bool(flabs_dict)
    else:
        logger.warning("Skipping FLabs projections and optimizer; no FLabs data.")

    combined_dict: Dict[str, Any] = {}
    if etr_data_available and flabs_available:
        combined_values, combined_dict = deps.create_combined_projections(
            data_dict, flabs_dict
        )
        deps.write_combined_sheet(setup_data["sheet"], combined_values)
    else:
        logger.warning(
            "Skipping combined projections because ETR or FLabs data is unavailable."
        )

    optimal_lineups = deps.optimize_lineups(
        data_dict,
        combined_dict,
        flabs_dict if flabs_available else {},
        etr_data_available,
        setup_data,
        team_tipoffs,
        team_matchups,
    )

    send_notifications = setup_data.get("send_notifications", True)
    notify_lineups = setup_data["notify_lineups"]
    try:
        deps.handle_notifications_and_changes(
            optimal_lineups,
            setup_data["bot"],
            setup_data["required_players"],
            setup_data["ignored_players"],
            setup_data["constraint_conflicts"],
            etr_data_available,
            combined_dict,
            notify_lineups,
            send_notifications=send_notifications,
            etr_last_updated=last_updated_on_etr,
            flabs_last_updated=flabs_created_dt,
        )
    except Exception:
        logger.exception(
            "NOTIFICATION_FAILURE send_notifications=%s notify_lineups=%s etr_available=%s last_updated_file=%s",
            send_notifications,
            list(notify_lineups.keys()),
            etr_data_available,
            last_updated_file,
        )
        raise

    deps.write_final_outputs(
        setup_data["sheet"],
        optimal_lineups,
        setup_data["sheet"].get_ignored_players(),
        setup_data["required_players"],
    )

    deps.write_last_updated(
        last_updated_file,
        etr_last_updated=last_updated_on_etr,
        flabs_last_updated=flabs_created_dt,
        required_players_signature=setup_data["required_players_signature"],
        ignored_players_signature=setup_data["ignored_players_signature"],
    )
