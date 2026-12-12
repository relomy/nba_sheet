import os

from nba_sheet.services.implementations.fantasylabs.flabs_csv_downloader import FlabsCSVDownloader


class _Resp:
    def __init__(self, ok=True, status_code=200, content=b"data"):
        self.ok = ok
        self.status_code = status_code
        self.content = content


class _Session:
    def __init__(self, resp):
        self._resp = resp

    def get(self, *_args, **_kwargs):
        return self._resp


def test_flabs_csv_downloader_saves_file(tmp_path) -> None:
    dest = tmp_path / "flabs.csv"
    downloader = FlabsCSVDownloader(_Session(_Resp()), logger=None)
    data = downloader.download({"csv_date_str": "1_1_2026"}, save_to=str(dest))
    assert data == b"data"
    assert os.path.exists(dest)


def test_flabs_csv_downloader_raises_on_failure() -> None:
    downloader = FlabsCSVDownloader(_Session(_Resp(ok=False, status_code=500)))
    try:
        downloader.download({"csv_date_str": "1_1_2026"})
        raise AssertionError("expected failure")
    except RuntimeError:
        assert True
