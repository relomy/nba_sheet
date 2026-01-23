import pytest

from services import lineup_handler
import services.player_deltas_service as deltas_service


@pytest.fixture
def temp_lineup_file(tmp_path, monkeypatch):
    path = tmp_path / "optimized_lineups.json"
    monkeypatch.setattr(lineup_handler, "LINEUP_FILE", str(path))
    return path


@pytest.fixture
def temp_metric_cache(tmp_path, monkeypatch):
    mapping = {
        "ETR DK Points": str(tmp_path / "etr_player_data.json"),
        "FL DK Points": str(tmp_path / "flabs_player_data.json"),
        "Averaged DK Points": str(tmp_path / "averaged_player_data.json"),
        "DK Points": str(tmp_path / "etr_player_data.json"),
        "Avg DK Points": str(tmp_path / "averaged_player_data.json"),
    }
    monkeypatch.setattr(deltas_service, "METRIC_CACHE_FILES", mapping)
    return mapping
