"""Shared ETR test helpers. nba_sheet imports stay inside functions: several modules import dfs-common,
which the optimizer-drift CI job lacks."""

import json
import logging
from datetime import UTC, datetime
from types import SimpleNamespace

PROJECTION_HTML = """
<script>{"players":[{"name":"Player A","team":"BOS","DK Position":"PG",
    "DK Salary":5400,"fpts":30.1,"isDefault":true}]}</script>
"""
T0 = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
PREVIOUS = datetime(2026, 12, 11, 1, 34, tzinfo=UTC)
SIGN_IN = "<html>wp-login</html>"
# ETR's message-only page before the day's projections are posted.
NOT_PUBLISHED = """
<script>window.PROJECTION_DATASET_1 = JSON.parse(`{"rows":[{"message":"NBA DFS Projections will release at 12 PM EST"}]}`)</script>
"""


class StubEtrService:
    """An EtrService stand-in that takes the constructor's arguments and logs in without a network."""

    def __init__(self, username: str, password: str, *, now) -> None:
        self.username = username
        self.password = password
        self.logged_in = False

    def login(self) -> None:
        self.logged_in = True


class FakeClock:
    def __init__(self, now: datetime = T0) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


class FakeEtrControl:
    """What the fake EtrService does and has seen, for one test."""

    def __init__(self) -> None:
        self.login_ok = False
        self.blocked = False
        self.logins = 0
        self.gets = 0
        self.page = PROJECTION_HTML

    def service_class(self) -> type:
        """A stand-in for EtrService whose login and projections GET succeed or fail as this control says."""
        control = self

        class FakeEtr(StubEtrService):
            def __init__(self, username: str, password: str, *, now) -> None:
                super().__init__(username, password, now=now)
                self.is_logged_in = False
                self.account_blocked = False

            def login(self) -> None:
                control.logins += 1
                self.is_logged_in = control.login_ok
                self.account_blocked = control.blocked

            def get(self, _url):
                control.gets += 1
                return SimpleNamespace(status_code=200, text=control.page, headers={})

        return FakeEtr


class _UnexpectedError(Exception):
    """An exception type the alert path does not anticipate."""


class FakeBot:
    """Fake WebhookSender: records messages; `fail` raises a send error, `crash` an unexpected one."""

    def __init__(self) -> None:
        self.sent: list[str] = []
        self.fail = False
        self.crash = False

    def send_message(self, message: str) -> None:
        from dfs_common.discord import WebhookSendError

        if self.crash:
            raise _UnexpectedError("socket exploded")
        if self.fail:
            raise WebhookSendError("discord down")
        self.sent.append(message)


class EtrRun:
    """One cron invocation at the run-setup seam: fake clock, state file, requests service, browser and bot."""

    def __init__(self, tmp_path, slate=None) -> None:
        self.path = tmp_path / "etr_cooldown.json"
        self.lock_path = str(tmp_path / "etr.lock")
        self.clock = FakeClock()
        self.slate = slate
        self.etr = FakeEtrControl()
        self.browser_starts = 0
        self.browser_html = PROJECTION_HTML
        self.lock_held = False
        self.sent: list[str] = []
        self._bot = SimpleNamespace(send_message=self.sent.append)

    def _browser(self, *_args) -> str:
        self.browser_starts += 1
        return self.browser_html

    def invoke(self):
        import nba_sheet.services.run_setup as setup_mod
        from nba_sheet.services.etr_cooldown import EtrCooldown
        from nba_sheet.services.implementations.etr.browser_login import acquire_lock
        from tests.typed_fixtures import run_config, services

        cooldown = EtrCooldown(self.path, self.clock, *([self.slate] if self.slate else []))
        decision = cooldown.begin()
        service, decision = setup_mod.login_etr(
            "u", "p", logging.getLogger("t"), decision, cooldown, self.clock, service_factory=self.etr.service_class()
        )
        svc = services(
            etr_service=service,
            flabs_disabled=True,
            etr_cooldown=cooldown,
            etr_decision=decision,
            bot=self._bot,
        )
        held = acquire_lock(self.lock_path) if self.lock_held else None
        try:
            return setup_mod.check_update_conditions(
                run_config(last_updated_etr=PREVIOUS),
                svc,
                self.clock(),
                fetch_html=self._browser,
                lock_path=self.lock_path,
            )[1]
        finally:
            if held is not None:
                held.close()

    def state(self) -> dict:
        return json.loads(self.path.read_text())

    def until(self) -> datetime:
        return datetime.fromisoformat(self.state()["do_not_contact_before"])
