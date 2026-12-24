"""Hand the ETR WordPress login between the requests cookie jar and the browser.

Only ETR's own `wordpress_` cookies cross over. Cloudflare's cookies are tied to the client that got them.
"""

from __future__ import annotations

import logging
from datetime import datetime
from http.cookiejar import Cookie, CookieJar
from typing import Any, Protocol

from playwright.sync_api import Error as PlaywrightError

from nba_sheet.services.implementations.etr.classifier import is_etr_url

logger = logging.getLogger(__name__)

_PREFIX = "wordpress_"
_LOGGED_IN_PREFIX = "wordpress_logged_in_"


class SharedSession(Protocol):
    """The saved requests session, in the browser's cookie format."""

    def browser_cookies(self) -> list[Any]: ...

    def save_browser_cookies(self, cookies: list[Any]) -> None: ...


def _is_login_cookie(name: str, domain: str) -> bool:
    return name.startswith(_PREFIX) and is_etr_url(f"https://{domain.lstrip('.')}")


def jar_to_browser(jar: CookieJar, now: datetime) -> list[dict[str, Any]]:
    """An expired cookie is left out: adding one would delete the browser's cookie of the same name."""
    return [
        {
            "name": cookie.name,
            "value": cookie.value or "",
            "domain": cookie.domain,
            "path": cookie.path,
            "secure": cookie.secure,
            # curl_cffi records the flag under this key.
            "httpOnly": cookie.get_nonstandard_attr("http_only") == "True",
            "expires": cookie.expires or -1,
        }
        for cookie in jar
        if _is_login_cookie(cookie.name, cookie.domain) and not (cookie.expires and cookie.expires <= now.timestamp())
    ]


def _jar_cookie(cookie: dict[str, Any]) -> Cookie:
    domain, expires = cookie["domain"], cookie["expires"]
    session_only = expires <= 0
    return Cookie(
        version=0,
        name=cookie["name"],
        value=cookie["value"],
        port=None,
        port_specified=False,
        domain=domain,
        domain_specified=domain.startswith("."),
        domain_initial_dot=domain.startswith("."),
        path=cookie["path"],
        path_specified=True,
        secure=cookie["secure"],
        expires=None if session_only else int(expires),
        discard=session_only,
        comment=None,
        comment_url=None,
        rest={"http_only": str(cookie["httpOnly"])},
    )


def replace_jar_login(jar: CookieJar, browser_cookies: list[Any]) -> bool:
    """Swap the jar's login cookies for the browser's. Leaves the jar alone if the browser holds no login."""
    login = [cookie for cookie in browser_cookies if _is_login_cookie(cookie["name"], cookie["domain"])]
    if not any(cookie["name"].startswith(_LOGGED_IN_PREFIX) for cookie in login):
        return False
    for old in [cookie for cookie in jar if _is_login_cookie(cookie.name, cookie.domain)]:
        jar.clear(old.domain, old.path, old.name)
    for cookie in login:
        jar.set_cookie(_jar_cookie(cookie))
    return True


def start_browser_session(context: Any, session: SharedSession | None, save_sign_in: bool) -> SharedSession | None:
    """Give the browser the saved session; return where to keep a new sign-in, if anywhere.

    Best effort: without the saved session the browser checks its own and signs in if it must.
    """
    if session is None:
        return None
    try:
        if cookies := session.browser_cookies():
            context.add_cookies(cookies)
    except (PlaywrightError, OSError) as exc:  # the message can carry cookie values
        logger.warning("Could not give the browser the saved ETR session: %s", type(exc).__name__)
    return session if save_sign_in else None


def keep_browser_session(context: Any, session: SharedSession) -> None:
    """Best effort: a session that cannot be saved must not lose the fetched projections."""
    try:
        session.save_browser_cookies(context.cookies())
    except (PlaywrightError, OSError) as exc:
        logger.warning("Could not save the browser's ETR session: %s", type(exc).__name__)
