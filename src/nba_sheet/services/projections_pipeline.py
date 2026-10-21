from __future__ import annotations

import logging

from nba_sheet import config as app_config
from nba_sheet.services.dfs_sheet_service import DfsSheetService
from nba_sheet.services.player_deltas_service import save_projection_data
from nba_sheet.services.player_name_resolver import resolve_flabs_names
from nba_sheet.services.projections.normalize import (
    get_metric_float,
    get_position,
    get_salary_int,
    get_team,
)
from nba_sheet.services.projections.parsing import normalize_salary_str, parse_salary_int_optional
from nba_sheet.services.schedule_enrichment import enrich_records_with_schedule
from nba_sheet.services.sheet_config import SheetNames, SheetRanges
from nba_sheet.services.types import ProjectionTable, SheetValues, TeamMatchups, TeamTipoffs
from nba_sheet.utils import to_float

ALIAS_FILE = str(app_config.alias_file_path())
UNMATCHED_FILE = str(app_config.unmatched_players_path())


def write_etr_sheet(
    sheet: DfsSheetService,
    data_dict: ProjectionTable,
    etr_changed: bool,
    force_update: bool,
    constraints_changed: bool,
) -> None:
    """Write ETR projections to sheet."""
    if not (etr_changed or force_update or constraints_changed):
        return
    values: SheetValues = [
        [
            "Team",
            "Name",
            "Position",
            "Salary",
            "Minutes",
            "DK Pts",
            "PTS/$1k",
            "DK Ceiling",
            "DK Own",
            "Game",
            "Tipoff (ET)",
        ]
    ]

    for name, player_data in data_dict.items():
        team = player_data.get("Team", "")
        position = player_data.get("DK Position", "")
        salary_str = player_data.get("DK Salary", "0").replace(",", "")
        salary = int(salary_str) if salary_str else 0

        if salary == 0:
            continue

        mins = to_float(player_data.get("Minutes", 0.0))
        dk_points = to_float(player_data.get("DK Points", 0.0))
        dk_ceiling = to_float(player_data.get("DK Ceiling", 0.0))
        dk_own = to_float(player_data.get("DK Own", 0.0))
        pts_per_dollar = round(dk_points / (salary / 1000), 2)
        game = player_data.get("Game", "")
        tipoff_et = player_data.get("Tipoff (ET)", "")

        values.append(
            [
                team,
                name,
                position,
                salary,
                mins,
                dk_points,
                pts_per_dollar,
                dk_ceiling,
                dk_own,
                game,
                tipoff_et,
            ]
        )

    if len(values) == 1:
        logging.getLogger(__name__).warning("Skipping ETR sheet update; no ETR projection rows available.")
        return

    own_idx = values[0].index("DK Own")
    values = [values[0]] + sorted(values[1:], key=lambda x: x[own_idx], reverse=True)

    sheet.clear_sheet_range(SheetRanges.ETR_PROJECTIONS_BODY, sheet_name=SheetNames.ETR_PROJECTIONS)
    sheet.write_values_to_sheet_range(values, SheetRanges.ETR_PROJECTIONS_BODY, sheet_name=SheetNames.ETR_PROJECTIONS)
    sheet.add_last_updated_timestamp(sheet_name=SheetNames.ETR_PROJECTIONS, cell=SheetRanges.LAST_UPDATED_CELL)


def process_flabs_projections(
    flabs_dict: ProjectionTable,
    data_dict: ProjectionTable,
    etr_all_dict: ProjectionTable,
    etr_data_available: bool,
    team_tipoffs: TeamTipoffs,
    team_matchups: TeamMatchups,
) -> ProjectionTable:
    """Process and enrich FLabs projections."""
    logger = logging.getLogger(__name__)
    if not flabs_dict:
        return {}

    if not etr_data_available:
        logger.warning("Skipping FLabs enrichment because ETR projections are unavailable.")
        return {}

    logger.info("Enriching FLabs projections...")

    before = len(flabs_dict)
    flabs_dict = {
        name: rec
        for name, rec in flabs_dict.items()
        if to_float(rec.get("Minutes", 0.0)) > 0 and to_float(rec.get("DK Points", 0.0)) > 0
    }
    logger.info(
        "FLabs: removed %d players with zero minutes/points before matching.",
        before - len(flabs_dict),
    )

    flabs_dict = resolve_flabs_names(
        flabs_dict,
        etr_all_dict,
        alias_path=ALIAS_FILE,
        unmatched_path=UNMATCHED_FILE,
        logger=logger,
    )

    main_teams = {str(rec.get("Team", "")).upper() for rec in data_dict.values()}

    for name, fl_player in flabs_dict.items():
        team = fl_player.get("Team", "").upper()
        minutes = fl_player.get("Minutes", 0.0)
        dk_points = fl_player.get("DK Points", 0.0)

        etr_rec = data_dict.get(name, etr_all_dict.get(name, {}))
        if not etr_rec:
            if team and team in main_teams:
                logger.warning(
                    "Player '%s' from FLabs not found in ETR data; will be removed due to missing salary/position.",
                    name,
                )
            else:
                logger.debug(
                    "Player '%s' from FLabs not in ETR data; skipping for optimizer.",
                    name,
                )
        salary_str = normalize_salary_str(etr_rec.get("DK Salary", "0") or "0")
        salary = parse_salary_int_optional(salary_str)
        pos = etr_rec.get("DK Position", "")

        pts_per_k = round(dk_points / (salary / 1000), 2) if salary else 0.0

        flabs_dict[name].update(
            {
                "Team": team,
                "Name": name,
                "Position": pos,
                "DK Position": pos,
                "Minutes": minutes,
                "DK Points": dk_points,
                "DK Salary": salary_str,
                "PTS/$1k": pts_per_k,
            }
        )

    before = len(flabs_dict)
    flabs_dict = {name: rec for name, rec in flabs_dict.items() if rec.get("DK Salary") not in ("0", 0, None, "")}
    logger.info("FLabs: removed %d players with no salary.", before - len(flabs_dict))

    enrich_records_with_schedule(flabs_dict, team_tipoffs, team_matchups)

    return flabs_dict


def write_flabs_sheet(sheet: DfsSheetService, flabs_dict: ProjectionTable) -> None:
    """Write FLabs projections to sheet."""
    logger = logging.getLogger(__name__)
    if not flabs_dict:
        return

    flabs_values: SheetValues = [
        [
            "Team",
            "Name",
            "Position",
            "Salary",
            "Minutes",
            "DK Pts",
            "PTS/$1k",
            "Game",
            "Tipoff (ET)",
        ]
    ]

    for name, rec in sorted(flabs_dict.items(), key=lambda x: x[1].get("DK Points", 0), reverse=True):
        flabs_values.append(
            [
                rec.get("Team", ""),
                name,
                rec.get("Position", ""),
                rec.get("DK Salary", 0),
                rec.get("Minutes", 0.0),
                rec.get("DK Points", 0.0),
                rec.get("PTS/$1k", 0.0),
                rec.get("Game", ""),
                rec.get("Tipoff (ET)", ""),
            ]
        )

    sheet.clear_sheet_range(SheetRanges.FLABS_PROJECTIONS_BODY, sheet_name=SheetNames.FLABS_PROJECTIONS)
    sheet.write_values_to_sheet_range(
        flabs_values,
        SheetRanges.FLABS_PROJECTIONS_BODY,
        sheet_name=SheetNames.FLABS_PROJECTIONS,
    )
    sheet.add_last_updated_timestamp(sheet_name=SheetNames.FLABS_PROJECTIONS, cell=SheetRanges.LAST_UPDATED_CELL)
    logger.info("FLabs projections written to sheet 'FLabs Projections'.")
    save_projection_data("FL DK Points", flabs_dict)


def create_combined_projections(
    data_dict: ProjectionTable, flabs_dict: ProjectionTable
) -> tuple[SheetValues, ProjectionTable]:
    """Create combined projections sheet data and dict."""
    combined_values: SheetValues = [
        [
            "Team",
            "Name",
            "DK Position",
            "Salary",
            "ETR DK Pts",
            "ETR Mins",
            "Flabs DK Pts",
            "Flabs Mins",
            "ETR PTS/$1k",
            "FLabs PTS/$1k",
            "DK Own",
            "Game",
            "Tipoff (ET)",
        ]
    ]
    combined_dict: ProjectionTable = {}

    for name, etr_rec in data_dict.items():
        fl_rec = flabs_dict.get(name, {})
        salary = get_salary_int(etr_rec)
        etr_points = get_metric_float(etr_rec, "DK Points", default=0.0)
        fl_points = get_metric_float(fl_rec, "DK Points", default=0.0)
        etr_pts_per_k = round(etr_points / (salary / 1000), 2) if salary else 0.0
        fl_pts_per_k = round(fl_points / (salary / 1000), 2) if salary else 0.0

        combined_values.append(
            [
                get_team(etr_rec),
                name,
                get_position(etr_rec),
                etr_rec.get("DK Salary", ""),
                etr_rec.get("DK Points", ""),
                etr_rec.get("Minutes", ""),
                fl_rec.get("DK Points", ""),
                fl_rec.get("Minutes", ""),
                etr_pts_per_k,
                fl_pts_per_k,
                etr_rec.get("DK Own", ""),
                etr_rec.get("Game", ""),
                etr_rec.get("Tipoff (ET)", ""),
            ]
        )

        avg_points = (etr_points + fl_points) / 2 if etr_points > 0 and fl_points > 0 else 0
        if avg_points > 0:
            combined_dict[name] = etr_rec.copy()
            combined_dict[name]["Avg DK Points"] = avg_points

    combined_values = [combined_values[0]] + sorted(combined_values[1:], key=lambda x: float(x[4] or 0), reverse=True)

    if combined_dict:
        save_projection_data("Averaged DK Points", combined_dict)

    return combined_values, combined_dict


def write_combined_sheet(sheet: DfsSheetService, combined_values: SheetValues) -> None:
    """Write combined projections to sheet."""
    logger = logging.getLogger(__name__)
    sheet.clear_sheet_range(
        SheetRanges.COMBINED_PROJECTIONS_BODY,
        sheet_name=SheetNames.COMBINED_PROJECTIONS,
    )
    sheet.write_values_to_sheet_range(
        combined_values,
        SheetRanges.COMBINED_PROJECTIONS_BODY,
        sheet_name=SheetNames.COMBINED_PROJECTIONS,
    )
    sheet.add_last_updated_timestamp(sheet_name=SheetNames.COMBINED_PROJECTIONS, cell=SheetRanges.LAST_UPDATED_CELL)
    logger.info("Combined projections written to sheet 'Combined Projections'.")
