import logging
import time

import requests
from requests.exceptions import RequestException

from .botinterface import BotInterface


class Discord(BotInterface):
    def __init__(self, webhook):
        self.webhook = webhook

    def _chunk_message(self, text: str, limit: int = 1900):
        """
        Yield chunks <= limit characters, preferring paragraph (\\n\\n) and then line breaks.
        Leaves headroom under 2000 for future prefixes/suffixes.
        """
        if not text:
            yield ""
            return

        # Prefer splitting on paragraphs
        parts = text.split("\n\n")
        buf = ""
        for p in parts:
            candidate = p if not buf else (buf + "\n\n" + p)
            if len(candidate) <= limit:
                buf = candidate
            else:
                # push buffered chunk
                if buf:
                    yield buf
                    buf = ""
                # if a single paragraph is too big, split by lines
                if len(p) <= limit:
                    yield p
                else:
                    lines = p.splitlines()
                    cur = ""
                    for line in lines:
                        cand = line if not cur else (cur + "\n" + line)
                        if len(cand) <= limit:
                            cur = cand
                        else:
                            if cur:
                                yield cur
                            # last resort: hard cut long line
                            remaining = line
                            while len(remaining) > limit:
                                yield remaining[:limit]
                                remaining = remaining[limit:]
                            cur = remaining
                    if cur:
                        yield cur
        if buf:
            yield buf

    def old_send_message(self, message):
        payload = {"content": message}
        requests.post(self.webhook, json=payload)

    def send_message(self, message):
        logger = logging.getLogger(__name__)

        chunks = [c for c in self._chunk_message(str(message) or "") if c.strip()]
        total = len(chunks)

        if total == 0:
            logger.warning("Discord: attempted to send an empty message; skipping.")
            return

        for idx, chunk in enumerate(chunks, start=1):
            # Add a small prefix if we’re sending multiple parts
            content = chunk if total == 1 else f"(part {idx}/{total})\n{chunk}"
            payload = {"content": content}

            try:
                resp = requests.post(self.webhook, json=payload, timeout=15)
            except RequestException as ex:
                logger.error("Discord webhook network error: %s", ex)
                # continue to next chunk to avoid total loss
                continue
            # Handle rate limiting
            if resp.status_code == 429:
                retry_after = 0.5
                try:
                    ra = resp.headers.get("Retry-After") or resp.json().get(
                        "retry_after"
                    )
                    if ra is not None:
                        retry_after = float(ra)
                except Exception:
                    pass
                logger.warning("Discord rate limited; sleeping for %.2fs", retry_after)
                time.sleep(retry_after)
                # one retry after sleep
                try:
                    resp = requests.post(self.webhook, json=payload, timeout=15)
                except RequestException as ex:
                    logger.error("Discord webhook retry failed: %s", ex)
                    continue
            if not (200 <= resp.status_code < 300):
                logger.error(
                    "Discord webhook post failed (status=%s): %s",
                    resp.status_code,
                    getattr(resp, "text", "<no body>")[:500],
                )
            else:
                # Gentle pacing to avoid bursts
                if total > 1:
                    time.sleep(0.35)
