"""Repository wrapper for SheetClient operations."""

from collections.abc import Sequence
from typing import Any

from dfs_common.sheets import SheetClient, get_first_sheet_name, normalize_range


class DfsSheetRepository:
    def __init__(self, client: SheetClient) -> None:
        self._client = client
        self.default_sheet_name = get_first_sheet_name(
            self._client.service, self._client.spreadsheet_id
        )

    def _normalize_range(self, cell_range: str, sheet_name: str | None) -> str:
        return normalize_range(cell_range, sheet_name or self.default_sheet_name)

    def read_range(self, cell_range: str, sheet_name: str | None = None) -> list[list[Any]]:
        full_range = self._normalize_range(cell_range, sheet_name)
        return self._client.get_values(full_range)

    def write_range(
        self,
        values: Sequence[Sequence[Any]],
        cell_range: str,
        sheet_name: str | None = None,
    ) -> None:
        full_range = self._normalize_range(cell_range, sheet_name)
        self._client.write_values([list(row) for row in values], full_range, value_input_option="USER_ENTERED")

    def clear_range(self, cell_range: str, sheet_name: str | None = None) -> None:
        full_range = self._normalize_range(cell_range, sheet_name)
        self._client.clear_range(full_range)
