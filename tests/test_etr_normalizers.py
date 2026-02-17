from nba_sheet.services.implementations.etr.normalizers import (
    build_canonical_header,
    canonicalize_header,
    clean_salary,
    clean_text,
    normalize_team,
)


class _Node:
    def __init__(self, text: str) -> None:
        self._text = text

    def get_text(self, sep: str, strip: bool = False) -> str:
        return self._text


def test_canonicalize_header_aliases() -> None:
    assert canonicalize_header("dk position") == "DK Position"
    assert canonicalize_header("Player Name") == "Name"


def test_clean_text_handles_objects() -> None:
    node = _Node("  hello  ")
    assert clean_text(node) == "hello"
    assert clean_text("  world ") == "world"


def test_clean_salary_and_team_normalize() -> None:
    assert clean_salary("$7,200") == "7200"
    assert normalize_team("jac") == "JAX"


def test_build_canonical_header_prefers_known_order() -> None:
    header = build_canonical_header({"DK Points", "Name", "Team"})
    assert header[:3] == ["Name", "Team", "DK Points"]
