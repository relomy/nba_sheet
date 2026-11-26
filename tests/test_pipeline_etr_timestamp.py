from datetime import datetime, timezone

from nba_sheet.pipeline import _etr_timestamp_to_save


def test_etr_timestamp_saved_only_when_etr_rows_loaded() -> None:
    fetched = datetime(2026, 11, 25, 22, 3, tzinfo=timezone.utc)
    previous = datetime(2026, 11, 22, 20, 52, tzinfo=timezone.utc)

    assert _etr_timestamp_to_save(True, fetched, previous) == fetched
    assert _etr_timestamp_to_save(False, fetched, previous) == previous
    assert _etr_timestamp_to_save(False, fetched, None) is None
