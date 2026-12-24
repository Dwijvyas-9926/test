"""Email: reading over IMAP, saving drafts, and sending over SMTP once the user has approved."""

from __future__ import annotations

import email
import email.policy
import imaplib
import mimetypes
import re
import smtplib
import ssl
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import getaddresses, make_msgid
from pathlib import Path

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

    def _write(self, to: str, subject: str, body: str, file: Path | None = None) -> EmailMessage:
        message = EmailMessage()
        try:
            message["From"], message["To"], message["Subject"] = self.address, to, subject
        except ValueError as error:
            raise MailError("The address or subject is not valid.") from error
        message.set_content(body)
        if file:
            kind = (mimetypes.guess_type(file.name)[0] or "application/octet-stream").split("/")
            message.add_attachment(
                file.read_bytes(), maintype=kind[0], subtype=kind[1], filename=file.name
            )
        return message

    def find_address(self, person: str) -> str:
        """The address someone last wrote from, so "email Ravi" works without typing it."""
        if re.fullmatch(r"[^@\s]+@[^@\s]+\.\w+", person.strip()):
            return person.strip()
        words = [w for w in re.findall(r"\w+", person.lower())]
        if not words:
            raise MailError("Who should it go to?")
        name = " ".join(re.findall(r"[A-Za-z0-9]+", person))
        if not name:
            raise MailError("Please give the email address.")
        box = self._connect()
        found: dict[str, int] = {}
        try:
            box.select("INBOX", readonly=True)
            _, data = box.uid("SEARCH", None, f'(FROM "{name}")')
            for number in data[0].split()[-30:]:
                _, parts = box.uid("FETCH", number, "(BODY.PEEK[HEADER.FIELDS (FROM)])")
                raw = next((p[1] for p in parts if isinstance(p, tuple)), b"")
                sender = str(email.message_from_bytes(raw, policy=email.policy.default)["From"])
                for shown, address in getaddresses([sender]):
                    if all(w in f"{shown} {address}".lower() for w in words):
                        found[address.lower()] = found.get(address.lower(), 0) + 1
        except (imaplib.IMAP4.error, OSError) as error:
            raise MailError(f"Searching email failed: {error}") from error
        finally:
            _close(box)
        if not found:
            raise MailError(f"No email from {person} was found. Give me the address.")
        if len(found) > 1:
            raise MailError(f"Several addresses match {person}: {', '.join(sorted(found))}. "
                            "Say which one.")
        return next(iter(found))

    def send(self, to: str, subject: str, body: str, file: Path | None = None) -> str:
        if not (self.address and self.password):
            raise MailError("Email is not set up yet. Add it in Settings.")
        message = self._write(to, subject, body, file)
        message["Message-ID"] = make_msgid(domain=self.address.rpartition("@")[2] or None)
        server = self.server.replace("imap", "smtp", 1).replace("outlook.office365", "office365")
        try:
            with smtplib.SMTP(server, 587, timeout=30) as out:
                out.starttls(context=ssl.create_default_context())
                out.login(self.address, self.password)
                out.send_message(message)
        except smtplib.SMTPAuthenticationError as error:
            raise MailError("The email server refused the sign-in for sending.") from error
        except smtplib.SMTPRecipientsRefused as error:
            raise MailError(f"The email server refused the address {to}.") from error
        except (smtplib.SMTPException, OSError) as error:
            raise MailError(f"The email was not sent: {error}") from error
        return f"Sent to {to}."

    def save_draft(self, to: str, subject: str, body: str) -> str:
        message = self._write(to, subject, body)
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
