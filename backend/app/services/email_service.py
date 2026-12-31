"""Email delivery for transactional messages (password reset, etc.).

ConsoleSender is used in development and tests — it logs the email body to stdout.
ResendSender is used in production when RESEND_API_KEY is set.

Never put passwords, tokens or secrets in email bodies beyond the single-use reset link.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from typing import Protocol

from app.core.config import settings

logger = logging.getLogger(__name__)


class EmailSender(Protocol):
    def send(self, *, to: str, subject: str, text: str, html: str) -> None: ...


class ConsoleSender:
    """Logs emails to stdout instead of sending them. Safe for dev and tests."""

    def send(self, *, to: str, subject: str, text: str, html: str) -> None:
        print(f"\n--- EMAIL (ConsoleSender) ---\nTo: {to}\nSubject: {subject}\n\n{text}\n---", flush=True)


class ResendSender:
    """Sends email via the Resend API (https://resend.com)."""

    _url = "https://api.resend.com/emails"

    def __init__(self, api_key: str, from_address: str) -> None:
        self._api_key = api_key
        self._from = from_address

    def send(self, *, to: str, subject: str, text: str, html: str) -> None:
        payload = json.dumps({"from": self._from, "to": [to], "subject": subject, "text": text, "html": html}).encode()
        req = urllib.request.Request(
            self._url,
            data=payload,
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
                "User-Agent": "QueryPilot/1.0",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status not in (200, 201):
                    logger.error("Resend returned unexpected status %d", resp.status)
        except urllib.error.HTTPError as err:
            logger.error("Resend HTTP error %d: %s", err.code, err.read().decode(errors="replace"))
            raise
        except OSError as err:
            logger.error("Resend network error: %s", err)
            raise


def get_email_sender() -> EmailSender:
    """Return ResendSender when RESEND_API_KEY is configured, else ConsoleSender.

    Raises RuntimeError in production when the key is missing — a silent fallback
    would print raw reset tokens (account-takeover risk) to the log stream.
    """
    key = settings.resend_api_key.get_secret_value()
    if key:
        return ResendSender(key, settings.email_from)
    if settings.app_env == "production":
        raise RuntimeError("RESEND_API_KEY is required in production but is not set.")
    return ConsoleSender()
