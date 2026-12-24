"""Email over IMAP: read-only, plus saving drafts. Benchmate has no way to send."""

from __future__ import annotations

import email
import email.policy
import imaplib
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

import lxml.html

MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


class MailError(Exception):
    """Email did not work. The message says why."""


@dataclass
class Message:
    number: str
    sender: str
    subject: str
    date: str
    text: str


class Mail:
    def __init__(self, server: str, address: str, password: str):
        self.server, self.address, self.password = server, address, password

    def _connect(self) -> imaplib.IMAP4:
        if not (self.address and self.password):
            raise MailError("Email is not set up yet. Add it in Settings.")
        try:
            box = imaplib.IMAP4_SSL(self.server, timeout=30)
        except OSError as error:
            raise MailError(f"Could not reach {self.server}.") from error
        try:
            box.login(self.address, self.password)
        except imaplib.IMAP4.error as error:
            raise MailError(
                "The email server refused the sign-in. Gmail needs an app password, not your "
                "normal one."
            ) from error
        return box

    def unread(self, days: int = 3, limit: int = 15) -> list[Message]:
        # IMAP wants English month names whatever the laptop's language.
        since = datetime.now(timezone.utc) - timedelta(days=days)
        day = f"{since.day}-{MONTHS[since.month - 1]}-{since.year}"
        return self._collect(f"(UNSEEN SINCE {day})", limit, chars=300)

    def read(self, number: str) -> Message:
        if not number.isascii() or not number.isdigit():
            raise MailError("Use the message number from the list of unread email.")
        found = self._collect(f"(UID {number})", 1, chars=8000)
        if not found:
            raise MailError(f"There is no message {number}.")
        return found[0]

    def _collect(self, search: str, limit: int, chars: int) -> list[Message]:
        box = self._connect()
        try:
            box.select("INBOX", readonly=True)  # reading must not mark anything as read
            _, data = box.uid("SEARCH", None, search)
            out = []
            for number in reversed(data[0].split()[-limit:]):
                _, parts = box.uid("FETCH", number, "(BODY.PEEK[]<0.200000>)")
                raw = next((p[1] for p in parts if isinstance(p, tuple)), None)
                if raw:
                    out.append(_parse(number.decode(), raw, chars))
            return out
        except (imaplib.IMAP4.error, OSError) as error:
            raise MailError(f"Reading email failed: {error}") from error
        finally:
            _close(box)

    def save_draft(self, to: str, subject: str, body: str) -> str:
        message = EmailMessage()
        try:
            message["From"], message["To"], message["Subject"] = self.address, to, subject
        except ValueError as error:
            raise MailError("The address or subject is not valid.") from error
        message.set_content(body)
        box = self._connect()
        try:
            _, folders = box.list()
            drafts = next(
                (m[1] for f in folders if f and b"\\Drafts" in f
                 and (m := re.search(rb'("(?:[^"\\]|\\.)*"|\S+)$', f))), b"Drafts",
            )
            status, _ = box.append(drafts.decode(), "(\\Draft)", None, message.as_bytes())
            if status != "OK":
                raise MailError("The email server did not accept the draft.")
        except (imaplib.IMAP4.error, OSError) as error:
            raise MailError(f"Saving the draft failed: {error}") from error
        finally:
            _close(box)
        return "Saved to your Drafts folder. Open your email to check and send it."


def _close(box: imaplib.IMAP4) -> None:
    try:
        box.logout()
    except (imaplib.IMAP4.error, OSError):
        pass


def _parse(number: str, raw: bytes, chars: int) -> Message:
    message = email.message_from_bytes(raw, policy=email.policy.default)
    text = ""
    try:
        part = message.get_body(("plain", "html"))
        if part:
            text = part.get_content()
            if part.get_content_type() == "text/html":
                text = lxml.html.fromstring(text).text_content() if text.strip() else ""
    except (KeyError, LookupError, ValueError, AttributeError, lxml.etree.LxmlError):
        text = "[This message could not be decoded.]"

    def header(name: str) -> str:
        try:
            return " ".join(str(message.get(name, "")).split())
        except (ValueError, IndexError, AttributeError):  # malformed headers are common in spam
            return "?"
    return Message(
        number, header("From"), header("Subject"), header("Date"), " ".join(text.split())[:chars]
    )
