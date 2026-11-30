"""
email_reader.py
----------------
Connects to Gmail over IMAP, reads unread emails, extracts metadata
(subject, sender, date, body, attachment presence), and marks emails
as processed once a ticket has been created for them.

Only stdlib (imaplib, email) is used here, per the spec.
"""

from __future__ import annotations

import email
import imaplib
from dataclasses import dataclass
from datetime import datetime
from email.header import decode_header
from email.message import Message
from email.utils import parseaddr

from config import gmail
from logger import get_logger

log = get_logger(__name__)


@dataclass
class RawEmail:
    message_id: str          # RFC 822 Message-ID header — stable unique key
    imap_uid: bytes          # IMAP UID, needed to flag/label the message later
    subject: str
    sender_name: str
    sender_email: str
    date: datetime | None
    body: str
    has_attachment: bool


def _decode(value: str | None) -> str:
    if not value:
        return ""
    parts = decode_header(value)
    decoded = ""
    for text, charset in parts:
        if isinstance(text, bytes):
            decoded += text.decode(charset or "utf-8", errors="replace")
        else:
            decoded += text
    return decoded.strip()


def _extract_body(msg: Message) -> str:
    """Prefer plain text; fall back to stripped HTML."""
    if msg.is_multipart():
        # First pass: look for text/plain
        for part in msg.walk():
            content_type = part.get_content_type()
            disposition = str(part.get("Content-Disposition", ""))
            if content_type == "text/plain" and "attachment" not in disposition:
                payload = part.get_payload(decode=True)
                if payload:
                    charset = part.get_content_charset() or "utf-8"
                    return payload.decode(charset, errors="replace").strip()
        # Fallback: text/html, naive tag strip
        for part in msg.walk():
            content_type = part.get_content_type()
            disposition = str(part.get("Content-Disposition", ""))
            if content_type == "text/html" and "attachment" not in disposition:
                payload = part.get_payload(decode=True)
                if payload:
                    charset = part.get_content_charset() or "utf-8"
                    html = payload.decode(charset, errors="replace")
                    return _strip_html(html).strip()
        return ""
    else:
        payload = msg.get_payload(decode=True)
        if not payload:
            return ""
        charset = msg.get_content_charset() or "utf-8"
        text = payload.decode(charset, errors="replace")
        if msg.get_content_type() == "text/html":
            text = _strip_html(text)
        return text.strip()


def _strip_html(html: str) -> str:
    import re

    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", html, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text


def _has_attachment(msg: Message) -> bool:
    if not msg.is_multipart():
        return False
    for part in msg.walk():
        disposition = str(part.get("Content-Disposition", ""))
        if "attachment" in disposition.lower():
            return True
        filename = part.get_filename()
        if filename:
            return True
    return False


class EmailReader:
    def __init__(self) -> None:
        self._conn: imaplib.IMAP4_SSL | None = None

    def connect(self) -> None:
        log.info("Connecting to Gmail via IMAP")
        conn = imaplib.IMAP4_SSL(gmail.imap_host, gmail.imap_port)
        conn.login(gmail.email, gmail.app_password)
        conn.select(gmail.mailbox)
        self._conn = conn
        log.info("Connected Gmail")

    def disconnect(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except imaplib.IMAP4.error:
                pass
            self._conn.logout()
            self._conn = None

    def fetch_unread(self) -> list[RawEmail]:
        """Fetch all unread emails as RawEmail objects. Does not mark as read."""
        assert self._conn is not None, "call connect() first"
        # Use Gmail's stable UIDs rather than sequence numbers, which can change
        # while the mailbox is being processed.
        status, data = self._conn.uid("search", None, "UNSEEN")
        if status != "OK":
            log.error("IMAP search for UNSEEN failed")
            return []

        uids = data[0].split()
        log.info(f"Found {len(uids)} unread emails")

        results: list[RawEmail] = []
        for uid in uids:
            raw = self._fetch_one(uid)
            if raw is not None:
                results.append(raw)
        return results

    def _fetch_one(self, uid: bytes) -> RawEmail | None:
        assert self._conn is not None
        # Peek so we don't mark as read until ticket creation succeeds.
        status, data = self._conn.uid("fetch", uid, "(BODY.PEEK[])")
        if status != "OK" or not data or data[0] is None:
            log.error(f"Failed to fetch email UID {uid!r}")
            return None

        raw_bytes = data[0][1]
        msg = email.message_from_bytes(raw_bytes)

        message_id = _decode(msg.get("Message-ID")) or f"no-id-{uid.decode()}"
        subject = _decode(msg.get("Subject"))
        sender_name, sender_email = parseaddr(_decode(msg.get("From")))
        date_header = msg.get("Date")
        parsed_date = None
        if date_header:
            try:
                parsed_date = email.utils.parsedate_to_datetime(date_header)
            except (TypeError, ValueError):
                parsed_date = None

        body = _extract_body(msg)
        has_attachment = _has_attachment(msg)

        return RawEmail(
            message_id=message_id,
            imap_uid=uid,
            subject=subject,
            sender_name=sender_name,
            sender_email=sender_email,
            date=parsed_date,
            body=body,
            has_attachment=has_attachment,
        )

    def mark_processed(self, raw: RawEmail) -> None:
        """Mark an email as Read and apply the 'Processed' Gmail label."""
        assert self._conn is not None
        try:
            status, _ = self._conn.uid("store", raw.imap_uid, "+FLAGS", "\\Seen")
            if status != "OK":
                raise imaplib.IMAP4.error("failed to mark message as read")
            label = gmail.processed_label
            if label:
                # Gmail uses X-GM-LABELS for label operations via IMAP extension.
                status, _ = self._conn.uid("store", raw.imap_uid, "+X-GM-LABELS", f'"{label}"')
                if status != "OK":
                    raise imaplib.IMAP4.error("failed to apply Processed label")
            log.info(f"Email Marked Processed (Message-ID: {raw.message_id})")
        except imaplib.IMAP4.error as exc:
            log.warning(f"Could not mark email {raw.message_id} as processed: {exc}")

    def __enter__(self) -> "EmailReader":
        self.connect()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.disconnect()
