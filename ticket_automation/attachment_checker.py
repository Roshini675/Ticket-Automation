"""
attachment_checker.py
----------------------
Per the spec: no OCR, no image analysis. This module only answers a
yes/no question — does the email have an attachment — for the ticket's
"Attachment" column. The actual detection happens in email_reader
(_has_attachment); this module exposes a clean, single-purpose function
so business logic doesn't need to know about email.message internals.
"""

from __future__ import annotations

from email_reader import RawEmail


def attachment_status(raw: RawEmail) -> str:
    """Return 'YES' or 'NO' for the ticket's Attachment column."""
    return "YES" if raw.has_attachment else "NO"
