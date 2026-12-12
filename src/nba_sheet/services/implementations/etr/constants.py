from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

# Canonical header order used when assembling output tables
CANONICAL_PREFERRED_HEADERS: Sequence[str] = [
    "Name",
    "Team",
    "DK Position",
    "YPosition",
    "DK Salary",
    "Minutes",
    "DK Points",
    "DKFloor",
    "DK Ceiling",
    "DK Own",
    "Slate",
    # pass-through fields often present in JSON
    "site",
    "opponent",
    "value",
    "slateId",
    "scenario",
    "slateName",
    "isDefault",
]

# Variants -> canonical headers
HEADER_ALIASES: Mapping[str, set[str]] = {
    # canonical -> possible variants seen in the wild
    "Name": {"player", "name", "player name"},
    "Team": {"team"},
    "DK Position": {"dk position", "pos", "position", "dk pos"},
    "YPosition": {"yposition", "eligible positions", "elig pos", "eligibility"},
    "DK Salary": {"dk salary", "sal", "salary"},
    "Minutes": {"mins", "minutes", "min"},
    "DK Points": {"dk points", "points", "proj", "projection", "proj dk pts"},
    "DKFloor": {"dkfloor", "floor", "dk floor"},
    "DK Ceiling": {"dk ceiling", "ceiling", "dkceiling"},
    "DK Own": {"dk own", "own", "ownership", "dk ownership", "field own"},
    "Slate": {"slate", "slate name"},
}

# Team code normalizations
POSITION_TEAM_NORMALIZATIONS: Mapping[str, str] = {
    "JAC": "JAX",
}

# Input JSON key mapping -> canonical headers
SOURCE_TO_CANON: Mapping[str, str] = {
    "player": "Name",
    "team": "Team",
    "position": "DK Position",  # YPosition can mirror this if missing
    "salary": "DK Salary",
    "minutes": "Minutes",
    "fpts": "DK Points",
    "ceiling": "DK Ceiling",
    "ownership": "DK Own",
    "slate": "Slate",
    "site": "site",
    "opponent": "opponent",
    "value": "value",
    "slateId": "slateId",
    "scenario": "scenario",
    "slateName": "slateName",
    "isDefault": "isDefault",
}

# Filtering defaults
PREFERRED_SITES: tuple[str, ...] = ("DK", "DraftKings")
PREFERRED_SLATES: tuple[str, ...] = ("MAIN",)
DEFAULT_FLAGS: tuple[object, ...] = ("true", "True", True)

# Precompiled regex for the explicit ETR JSON block
# ETR uses either a legacy template literal or a JSON-encoded string literal.
PROJECTION_DATASET_RE: re.Pattern[str] = re.compile(
    r'PROJECTION_DATASET_\d+\s*=\s*JSON\.parse\(\s*(?:`(?P<template>.*?)`|(?P<string>"(?:\\.|[^"\\])*"))\s*\)',
    re.DOTALL,
)

__all__ = [
    "CANONICAL_PREFERRED_HEADERS",
    "DEFAULT_FLAGS",
    "HEADER_ALIASES",
    "POSITION_TEAM_NORMALIZATIONS",
    "PREFERRED_SITES",
    "PREFERRED_SLATES",
    "PROJECTION_DATASET_RE",
    "SOURCE_TO_CANON",
]
