"""The user's own mailbox: sending over SMTP and reading over IMAP.

The address and app password are stored encrypted with the same key as the
LinkedIn token. Mail is opened read-only, so nothing is marked as read, moved,
or deleted.
"""

from __future__ import annotations

import imaplib
import json
import re
import smtplib
import ssl
from contextlib import contextmanager
from datetime import datetime
from email import message_from_bytes, policy
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Iterator, Optional

from auth.token_manager import TokenManager
from config import settings
from logger import logger

TIMEOUT = 30
MAX_MESSAGE_BYTES = 2_000_000
_MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()

# domain -> (IMAP host, SMTP host)
PROVIDERS = {
    "gmail.com": ("imap.gmail.com", "smtp.gmail.com"),
    "googlemail.com": ("imap.gmail.com", "smtp.gmail.com"),
    "yahoo.com": ("imap.mail.yahoo.com", "smtp.mail.yahoo.com"),
    "yahoo.in": ("imap.mail.yahoo.com", "smtp.mail.yahoo.com"),
    "yahoo.co.in": ("imap.mail.yahoo.com", "smtp.mail.yahoo.com"),
    "zohomail.in": ("imap.zoho.in", "smtp.zoho.in"),
    "zohomail.com": ("imap.zoho.com", "smtp.zoho.com"),
}
MICROSOFT_DOMAINS = {"outlook.com", "hotmail.com", "live.com", "msn.com", "outlook.in"}


class EmailError(RuntimeError):
    """The email was refused. Sending it again would not help."""


class EmailOfflineError(EmailError):
    """Nothing was sent and trying again later is safe."""


class EmailLoginError(EmailOfflineError):
    """The mailbox refused the address or app password. Nothing was sent."""


class EmailUncertainError(EmailError):
    """The connection broke while sending, so the email may have gone out."""


def _login_help(address: str) -> str:
    return (
        f"{address} refused the login. Use an app password, not your normal password, "
        "and run: python runner.py connect-email"
    )


class EmailAccount:
    def __init__(self, path: Optional[Path] = None, tokens: Optional[TokenManager] = None) -> None:
        self.path = Path(path or settings.EMAIL_ACCOUNT_PATH)
        self._tokens = tokens or TokenManager()

    # -- settings ------------------------------------------------------
    def save(self, address: str, password: str, imap_host: str, smtp_host: str) -> None:
        data = {
            "address": address,
            "password": password,
            "imap_host": imap_host,
            "smtp_host": smtp_host,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_bytes(self._tokens.fernet.encrypt(json.dumps(data).encode("utf-8")))

    def load(self) -> Optional[dict[str, str]]:
        if not self.path.exists():
            return None
        try:
            return json.loads(self._tokens.fernet.decrypt(self.path.read_bytes()))
        except Exception:
            logger.error("The saved email account cannot be read. Run: python runner.py connect-email")
            return None

    def forget(self) -> bool:
        existed = self.path.exists()
        self.path.unlink(missing_ok=True)
        return existed

    @property
    def address(self) -> Optional[str]:
        data = self.load()
        return data["address"] if data else None

    def _required(self) -> dict[str, str]:
        data = self.load()
        if not data:
            raise EmailLoginError("No email account is connected. Run: python runner.py connect-email")
        return data

    # -- sending -------------------------------------------------------
    def _smtp(self, host: str) -> smtplib.SMTP:
        return smtplib.SMTP_SSL(host, 465, timeout=TIMEOUT, context=ssl.create_default_context())

    def _open_smtp(self) -> tuple[smtplib.SMTP, str]:
        data = self._required()
        try:
            server = self._smtp(data["smtp_host"])
        except (OSError, smtplib.SMTPException) as exc:
            raise EmailOfflineError("Could not reach the mail server. Nothing was sent.") from exc
        try:
            server.login(data["address"], data["password"])
        except smtplib.SMTPAuthenticationError as exc:
            server.close()
            raise EmailLoginError(_login_help(data["address"])) from exc
        except (OSError, smtplib.SMTPException) as exc:
            server.close()
            raise EmailOfflineError("Could not sign in to the mail server. Nothing was sent.") from exc
        return server, data["address"]

    def send(self, message: EmailMessage) -> None:
        server, address = self._open_smtp()
        try:
            server.send_message(message, from_addr=address)
        except smtplib.SMTPRecipientsRefused as exc:
            code = max((c for c, _ in exc.recipients.values()), default=550)
            if code < 500:
                raise EmailOfflineError("The mail server asked to try again later.") from exc
            raise EmailError("The mail server refused this email address.") from exc
        except smtplib.SMTPResponseException as exc:
            if exc.smtp_code < 500:
                raise EmailOfflineError("The mail server asked to try again later.") from exc
            raise EmailError(f"The mail server refused the email (code {exc.smtp_code}).") from exc
        except (OSError, smtplib.SMTPException) as exc:
            raise EmailUncertainError(
                "The connection broke while sending. Look in your Sent folder. It will not be sent again."
            ) from exc
        finally:
            server.close()

    # -- reading -------------------------------------------------------
    def _imap(self, host: str) -> imaplib.IMAP4:
        return imaplib.IMAP4_SSL(host, 993, ssl_context=ssl.create_default_context(), timeout=TIMEOUT)

    @contextmanager
    def inbox(self) -> Iterator["Inbox"]:
        data = self._required()
        try:
            conn = self._imap(data["imap_host"])
        except (OSError, imaplib.IMAP4.error) as exc:
            raise EmailOfflineError("Could not reach the mailbox.") from exc
        try:
            try:
                conn.login(data["address"], data["password"])
            except imaplib.IMAP4.abort as exc:
                raise EmailOfflineError("The mailbox closed the connection.") from exc
            except imaplib.IMAP4.error as exc:
                raise EmailLoginError(_login_help(data["address"])) from exc
            try:
                status, _ = conn.select("INBOX", readonly=True)
                if status != "OK":
                    raise EmailOfflineError("Could not open the inbox.")
                yield Inbox(conn)
            except (OSError, imaplib.IMAP4.error) as exc:
                raise EmailOfflineError("The connection to the mailbox broke.") from exc
        finally:
            try:
                conn.logout()
            except (OSError, imaplib.IMAP4.error):
                pass

    def check(self) -> None:
        """Sign in to both servers. Raises an EmailError with help for the user."""
        server, _ = self._open_smtp()
        server.close()
        with self.inbox():
            pass


class Inbox:
    """An open, read-only inbox."""

    def __init__(self, conn: imaplib.IMAP4) -> None:
        self._conn = conn

    @staticmethod
    def _quote(value: str) -> str:
        if not value.isascii() or re.search(r'["\\\r\n]', value):
            raise ValueError("Unsupported character in a mailbox search.")
        return f'"{value}"'

    def search_from(self, sender: str, since: datetime, limit: int = 200) -> list[bytes]:
        """UIDs of messages from a sender (substring match), oldest first."""
        day = f"{since.day:02d}-{_MONTHS[since.month - 1]}-{since.year}"
        status, data = self._conn.uid("SEARCH", "FROM", self._quote(sender), "SINCE", day)
        if status != "OK":
            raise EmailOfflineError("The mailbox could not search.")
        return (data[0] or b"").split()[-limit:]

    def fetch(self, uid: bytes) -> Optional[EmailMessage]:
        """Read one message without marking it as read."""
        status, data = self._conn.uid("FETCH", uid.decode(), f"(BODY.PEEK[]<0.{MAX_MESSAGE_BYTES}>)")
        raw = next((part[1] for part in data or [] if isinstance(part, tuple)), None)
        if status != "OK" or raw is None:
            return None
        return message_from_bytes(raw, policy=policy.default)  # type: ignore[return-value]


def header(message: Any, name: str) -> str:
    """Read a header as one line. Broken headers from the outside become empty."""
    try:
        return re.sub(r"\s+", " ", str(message.get(name) or "")).strip()
    except Exception:
        return ""
