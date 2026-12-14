import json
import logging
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from dfs_common.discord import WebhookSendError

import nba_sheet.services.run_setup as setup_mod
from nba_sheet.services.etr_alerts import failure_reason, format_et
from nba_sheet.services.etr_cooldown import EtrCooldown
from nba_sheet.services.providers import etr_provider
from nba_sheet.services.slate_window import SlateWindow
from tests.clock_lock import FIXED_NOW
from tests.etr_helpers import PROJECTION_HTML
from tests.typed_fixtures import run_config, services

pytestmark = pytest.mark.usefixtures("frozen_now")

FIRST = datetime(2026, 12, 12, 23, 0, tzinfo=UTC)
LAST = datetime(2026, 12, 13, 3, 0, tzinfo=UTC)
WINDOW = SlateWindow(first_tip=FIRST, last_tip=LAST)
MIN = timedelta(minutes=1)
PREVIOUS = datetime(2026, 12, 11, 1, 34, tzinfo=UTC)
BLOCK = "<p>We’ve noticed unusually high activity on this account.</p>"
SIGN_IN = "<html>wp-login</html>"
BEFORE_WINDOW = FIRST - 90 * MIN
IN_WINDOW = FIRST - 50 * MIN
IN_PRE_TIP = FIRST - 10 * MIN


class _UnexpectedError(Exception):
    """An exception type the alert path does not anticipate."""


class _Bot:
    """Fake WebhookSender: records messages; `fail` raises a send error, `crash` an unexpected one."""

    def __init__(self) -> None:
        self.sent: list[str] = []
        self.fail = False
        self.crash = False

    def send_message(self, message: str) -> None:
        if self.crash:
            raise _UnexpectedError("socket exploded")
        if self.fail:
            raise WebhookSendError("discord down")
        self.sent.append(message)


class _Etr:
    """The requests service: logged out (the browser supplies projections) unless `html` is the requests page."""

    username = "user"
    password = "secret-pw"

    def __init__(self, html: str | None = None) -> None:
        self.html = html
        self.is_logged_in = html is not None

    def get(self, _url):
        return SimpleNamespace(status_code=200, text=self.html, headers={})


class _Run:
    def __init__(self, tmp_path, monkeypatch) -> None:
        self.path = tmp_path / "etr_cooldown.json"
        self.now = BEFORE_WINDOW
        self.html = SIGN_IN
        self.requests_html: str | None = None  # a usable requests page clears the cooldown; the browser does not
        self.bot = _Bot()
        monkeypatch.setattr(etr_provider, "LOCK_PATH", str(tmp_path / "etr.lock"))
        monkeypatch.setattr(etr_provider, "fetch_projections_html", lambda *_a: self.html)

    def invoke(self, at: datetime) -> None:
        self.now = at
        cooldown = EtrCooldown(self.path, lambda: self.now, lambda _now: WINDOW)
        svc = services(
            etr_service=_Etr(self.requests_html),
            flabs_disabled=True,
            bot=self.bot,
            etr_cooldown=cooldown,
            etr_decision=cooldown.begin(),
        )
        setup_mod.check_update_conditions(
            run_config(last_updated_etr=PREVIOUS, force_update=True), svc, now=lambda: FIXED_NOW
        )

    def state(self) -> dict:
        return json.loads(self.path.read_text())


@pytest.fixture
def run(tmp_path, monkeypatch) -> _Run:
    return _Run(tmp_path, monkeypatch)


def test_failure_inside_window_alerts_once_per_episode(run) -> None:
    run.invoke(IN_WINDOW)
    assert run.bot.sent == [
        "ETR is failing: ETR sign-in is required. Projections are stale. Next ETR attempt: 5:40 PM ET."
    ]
    run.invoke(IN_WINDOW + 6 * MIN)
    run.invoke(IN_WINDOW + 40 * MIN)  # a second failure in the same episode
    assert len(run.bot.sent) == 1


def test_no_alert_outside_the_window(run) -> None:
    run.invoke(BEFORE_WINDOW)
    assert run.bot.sent == []
    assert run.state()["failure_count"] == 1


def test_episode_begun_before_window_alerts_when_window_opens_and_only_once(run) -> None:
    run.invoke(BEFORE_WINDOW)
    run.invoke(FIRST - 59 * MIN)  # window open, cooldown clamped to its start so this fetch fails again
    assert len(run.bot.sent) == 1
    run.invoke(FIRST - 40 * MIN)
    assert len(run.bot.sent) == 1


def test_blocked_alert_names_category(run) -> None:
    run.html = BLOCK
    run.invoke(IN_WINDOW)
    assert run.bot.sent[0] == (
        "ETR is blocked: ETR blocked the account for unusually high activity. "
        "Projections are stale. Next ETR attempt: 5:40 PM ET."
    )


def test_failed_pre_tip_attempt_sends_stale_alert_once(run) -> None:
    run.invoke(FIRST - 30 * MIN)  # failure alert; the 30 min cooldown runs into the pre-tip window
    run.invoke(IN_PRE_TIP)  # pre-tip override fails
    assert run.bot.sent[1] == (
        "ETR is stale going into lock: the pre-tip attempt failed (ETR sign-in is required). "
        "Next ETR attempt: 6:20 PM ET."
    )
    run.invoke(IN_PRE_TIP + 6 * MIN)
    assert len(run.bot.sent) == 2


def test_recovery_only_after_a_failure_alert(run) -> None:
    run.invoke(IN_WINDOW)
    run.requests_html = PROJECTION_HTML
    run.invoke(IN_WINDOW + 40 * MIN)
    assert run.bot.sent[-1] == "ETR has recovered: usable projections were fetched."
    assert run.state()["alerted"] is False
    run.invoke(IN_WINDOW + 50 * MIN)
    assert len(run.bot.sent) == 2


def test_no_recovery_when_no_alert_was_sent(run) -> None:
    run.invoke(BEFORE_WINDOW)
    run.requests_html = PROJECTION_HTML
    run.invoke(FIRST - 70 * MIN + 16 * MIN)
    assert run.bot.sent == []
    run.invoke(FIRST - 20 * MIN)
    assert run.bot.sent == []


def test_stale_marker_from_an_old_episode_clears_silently_outside_the_window(run) -> None:
    run.invoke(BEFORE_WINDOW)
    state = run.state()
    state.update(failure_count=0, alerted=True)
    run.path.write_text(json.dumps(state))
    run.html = PROJECTION_HTML
    run.invoke(BEFORE_WINDOW + 20 * MIN)
    assert run.bot.sent == []
    assert run.state()["alerted"] is False


def test_failed_send_does_not_set_marker_and_retries(run, caplog) -> None:
    run.bot.fail = True
    run.invoke(IN_WINDOW)
    assert run.state()["alerted"] is False
    run.bot.fail = False
    run.invoke(IN_WINDOW + 6 * MIN)
    assert len(run.bot.sent) == 1
    assert run.state()["alerted"] is True


def test_raising_webhook_never_breaks_the_run(run, caplog) -> None:
    run.bot.crash = True
    with caplog.at_level(logging.WARNING):
        run.invoke(IN_WINDOW)
    assert "ETR alert" in caplog.text
    assert run.state()["failure_count"] == 1


def test_alert_text_has_no_secrets(run) -> None:
    run.html = BLOCK + "secret-pw cookie=abc https://discord.com/api/webhooks/1/x"
    run.invoke(IN_WINDOW)
    text = " ".join(run.bot.sent)
    for banned in ("secret-pw", "cookie", "http", "user"):
        assert banned not in text


def test_missing_or_corrupt_marker_defaults_to_not_alerted(run) -> None:
    run.invoke(BEFORE_WINDOW)
    state = run.state()
    state["alerted"] = "yes"
    state["stale_alerted_slate"] = 5
    run.path.write_text(json.dumps(state))
    run.invoke(IN_WINDOW)
    assert len(run.bot.sent) == 1


def test_failing_alert_is_sent_again_for_each_slate_of_a_long_outage(run) -> None:
    run.invoke(IN_WINDOW)
    state = run.state()
    state.update(alerted=True, failing_alerted_slate="2026-12-11")  # alerted during yesterday's slate
    run.path.write_text(json.dumps(state))
    run.invoke(IN_WINDOW + 40 * MIN)
    assert len(run.bot.sent) == 2
    assert run.state()["failing_alerted_slate"] == "2026-12-12"
    run.invoke(IN_WINDOW + 80 * MIN)
    assert len(run.bot.sent) == 2


def test_alert_does_not_repeat_when_its_marker_cannot_be_saved(run, monkeypatch, caplog) -> None:
    monkeypatch.setattr(EtrCooldown, "record_alert", lambda *_a, **_k: False)
    with caplog.at_level(logging.WARNING):
        for minutes in (0, 6, 12):
            run.invoke(IN_WINDOW + minutes * MIN)
    assert len(run.bot.sent) <= 1
    assert "marker" in caplog.text


@pytest.mark.parametrize(
    ("category", "reason"),
    [
        ("account_blocked", "ETR blocked the account for unusually high activity"),
        ("cloudflare_challenge", "Cloudflare challenged the request"),
        ("sign_in_required", "ETR sign-in is required"),
        ("unusable_projections", "ETR returned no usable projections"),
        ("requests_login_failed", "ETR login failed"),
        ("error", "ETR failed with an unexpected error"),
        ("something_new", "ETR failed with an unexpected error"),
    ],
)
def test_failure_reason_uses_plain_wording(category, reason) -> None:
    assert failure_reason(category) == reason


def test_missing_category_reads_as_unknown() -> None:
    assert failure_reason(None) == "ETR failed with an unexpected error"


@pytest.mark.parametrize(
    ("moment", "text"),
    [
        (datetime(2026, 12, 12, 22, 40, tzinfo=UTC), "5:40 PM ET"),  # EST
        (datetime(2026, 7, 1, 16, 5, tzinfo=UTC), "12:05 PM ET"),  # EDT
        (datetime(2026, 12, 12, 5, 0, tzinfo=UTC), "12:00 AM ET"),
    ],
)
def test_times_are_shown_in_eastern(moment, text) -> None:
    assert format_et(moment) == text
