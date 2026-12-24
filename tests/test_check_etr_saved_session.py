"""check_etr uses the updater's saved session, and signs in only when asked."""

import json
import pickle
from datetime import timedelta
from types import SimpleNamespace

import pytest
from curl_cffi import requests as curl_requests

from nba_sheet import config
from nba_sheet.cli import check_etr
from nba_sheet.services.etr_cooldown import EtrCooldown
from nba_sheet.services.implementations.etr_service import EtrService
from tests.clock_lock import FIXED_NOW
from tests.etr_helpers import PROJECTION_HTML

pytestmark = pytest.mark.usefixtures("frozen_now")

LOGGED_IN = "You are logged in to your account"
LOGIN_PAGE = "<html><form id='loginform'></form></html>"


class FakeEtr:
    """ETR as the HTTP session sees it: one valid login cookie, and credentials that may be accepted."""

    def __init__(self) -> None:
        self.valid = "saved"
        self.accept_credentials = True
        self.challenge = False
        self.gets: list[str] = []
        self.posts: list[str] = []

    def session(self) -> SimpleNamespace:
        cookies = curl_requests.Cookies()

        def get(url, **_kwargs):
            self.gets.append(url)
            if self.challenge:
                return SimpleNamespace(status_code=403, text="Just a moment", headers={"cf-mitigated": "challenge"})
            if url == check_etr.ETR_PROJECTIONS_URL:
                return SimpleNamespace(status_code=200, text=PROJECTION_HTML, headers={})
            logged_in = cookies.get("wordpress_logged_in_test") == self.valid
            return SimpleNamespace(status_code=200, text=LOGGED_IN if logged_in else LOGIN_PAGE, headers={})

        def post(url, **_kwargs):
            self.posts.append(url)
            if self.accept_credentials:
                self.valid = "fresh"
                cookies.set("wordpress_logged_in_test", "fresh", domain="establishtherun.com")
            return SimpleNamespace(status_code=200, text="", headers={})

        return SimpleNamespace(cookies=cookies, get=get, post=post)


@pytest.fixture
def etr(monkeypatch):
    fake = FakeEtr()
    monkeypatch.setattr(EtrService, "_new_session", lambda self: fake.session())
    monkeypatch.setattr(check_etr, "load_config", lambda: {"etr_username": "user1", "etr_password": "s3cret-pw"})
    return fake


@pytest.fixture
def cookie_file(monkeypatch, tmp_path):
    path = tmp_path / "cookies_etr.pkl"
    monkeypatch.setattr(EtrService, "COOKIE_FILE", str(path))
    return path


def _save(path, value="saved", *, age=timedelta(hours=1)) -> bytes:
    cookies = curl_requests.Cookies()
    cookies.set("wordpress_logged_in_test", value, domain="establishtherun.com")
    path.write_bytes(pickle.dumps((cookies, (FIXED_NOW - age).timestamp())))
    return path.read_bytes()


def _sign_ins() -> int:
    path = config.etr_sign_ins_path()
    return json.loads(path.read_text())["nba"] if path.exists() else 0


def _output(capsys) -> dict:
    out = capsys.readouterr().out
    assert "s3cret-pw" not in out and "user1" not in out
    return json.loads(out)


def test_default_mode_uses_the_saved_session_and_leaves_its_file_alone(etr, cookie_file, capsys):
    before = _save(cookie_file)

    assert check_etr.main() == 0

    result = _output(capsys)
    assert result["authenticated"] is True
    assert result["usable_rows"] == 1
    assert "error" not in result and "session_saved" not in result
    assert etr.posts == []
    assert _sign_ins() == 0
    assert cookie_file.read_bytes() == before


@pytest.mark.parametrize(
    "content,error",
    [
        (None, "no_usable_saved_session"),
        ("expired", "no_usable_saved_session"),
        (b"", "no_usable_saved_session"),
        (b"not a pickle", "no_usable_saved_session"),
        ("rejected", "saved_session_rejected"),
    ],
    ids=["missing", "expired", "empty", "corrupt", "rejected"],
)
def test_default_mode_without_an_accepted_session_never_signs_in(etr, cookie_file, capsys, content, error):
    before = None
    if content == "expired":
        before = _save(cookie_file, age=timedelta(days=15))
    elif content == "rejected":
        before = _save(cookie_file, "ended")
    elif content is not None:
        cookie_file.write_bytes(content)
        before = content

    assert check_etr.main() == 1

    result = _output(capsys)
    assert (result["authenticated"], result["error"]) == (False, error)
    assert etr.posts == []
    assert check_etr.ETR_PROJECTIONS_URL not in etr.gets
    assert _sign_ins() == 0
    assert (cookie_file.read_bytes() if cookie_file.exists() else None) == before


def test_a_cloudflare_challenge_is_not_reported_as_a_rejected_session(etr, cookie_file, capsys):
    _save(cookie_file)
    etr.challenge = True

    assert check_etr.main() == 1

    result = _output(capsys)
    assert result["category"] == "cloudflare_challenge"
    assert "error" not in result
    assert etr.posts == []


def test_sign_in_counts_one_attempt_and_saves_the_login_for_the_updater(etr, cookie_file, capsys):
    _save(cookie_file)

    assert check_etr.main(sign_in=True) == 0

    result = _output(capsys)
    assert (result["authenticated"], result["session_saved"]) == (True, True)
    assert len(etr.posts) == 1
    assert _sign_ins() == 1
    cookies, saved_at = pickle.loads(cookie_file.read_bytes())
    assert cookies.get("wordpress_logged_in_test") == "fresh"
    assert saved_at == FIXED_NOW.timestamp()


def test_a_failed_sign_in_leaves_the_saved_session_untouched(etr, cookie_file, capsys):
    before = _save(cookie_file)
    etr.accept_credentials = False

    assert check_etr.main(sign_in=True) == 1

    result = _output(capsys)
    assert result["authenticated"] is False
    assert "session_saved" not in result
    assert _sign_ins() == 1
    assert cookie_file.read_bytes() == before


def test_sign_in_that_cannot_be_saved_fails(etr, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(EtrService, "COOKIE_FILE", str(tmp_path / "missing" / "cookies_etr.pkl"))

    assert check_etr.main(sign_in=True) == 1

    assert _output(capsys)["session_saved"] is False


@pytest.mark.parametrize("sign_in", [False, True], ids=["default", "sign-in"])
def test_neither_mode_contacts_etr_during_a_block_hold(etr, cookie_file, capsys, sign_in):
    before = _save(cookie_file)
    EtrCooldown(config.etr_cooldown_path(), lambda: FIXED_NOW).record_outside_failure("locked_out")

    assert check_etr.main(sign_in=sign_in) == 1

    assert _output(capsys)["cooldown"]["category"] == "locked_out"
    assert etr.gets == [] and etr.posts == []
    assert _sign_ins() == 0
    assert cookie_file.read_bytes() == before


@pytest.mark.parametrize("other", [["--chromium"], ["--rendered-html", "page.html"]])
def test_sign_in_excludes_the_other_modes(other, capsys):
    with pytest.raises(SystemExit):
        check_etr._argument_parser().parse_args(["--sign-in", *other])
    assert "not allowed with" in capsys.readouterr().err
