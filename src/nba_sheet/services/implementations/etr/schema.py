from __future__ import annotations

from typing import Dict, List, TypedDict

CANONICAL_KEY = str  # alias for readability


class PlayerRow(TypedDict, total=False):
    Name: str
    Team: str
    DK_Position: (
        str  # internal note: we keep headers in canonical form at the table layer
    )
    YPosition: str
    DK_Salary: str
    Minutes: str
    DK_Points: str
    DKFloor: str
    DK_Ceiling: str
    DK_Own: str
    Slate: str
    site: str
    opponent: str
    value: str
    slateId: str
    scenario: str
    slateName: str
    isDefault: str


Table = List[List[str]]  # [header, *rows]
DictTable = Dict[str, Dict[str, str]]  # { player_name: { col: val } }
