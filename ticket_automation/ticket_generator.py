"""
ticket_generator.py
--------------------
- Generates sequential, non-duplicate ticket IDs (TKT-0001, TKT-0002, ...)
  persisted to disk so restarts don't reuse IDs.
- Decides ticket Status from the AI confidence score.
- Detects likely-duplicate tickets by comparing customer + subject +
  issue summary against recently created tickets.
- Assembles the final Ticket dataclass that sheet_writer appends.
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass, asdict
from datetime import datetime
from pathlib import Path

from ai_analyzer import AnalysisResult
from attachment_checker import attachment_status
from business_rules import DeterministicFields
from config import app
from email_reader import RawEmail
from logger import get_logger
from utils import read_json, write_json

log = get_logger(__name__)

_COUNTER_FILE: Path = app.ticket_counter_file

_SIMILARITY_THRESHOLD = 0.85  # 0..1, higher = stricter duplicate matching


@dataclass
class Ticket:
    ticket_id: str
    date: str
    customer: str
    customer_id: str
    product: str
    sub_module: str
    screen_page: str
    issue_type: str
    issue_summary: str
    priority: str
    attachment: str
    status: str
    assigned_to: str
    confidence: int
    email_message_id: str
    processed_time: str

    def as_row(self) -> list[str]:
        """Ordered list matching the Google Sheet column spec exactly."""
        return [
            self.ticket_id,
            self.date,
            self.customer,
            self.customer_id,
            self.product,
            self.sub_module,
            self.screen_page,
            self.issue_type,
            self.issue_summary,
            self.priority,
            self.attachment,
            self.status,
            self.assigned_to,
            str(self.confidence),
            self.email_message_id,
            self.processed_time,
        ]


def _next_ticket_number() -> int:
    state = read_json(_COUNTER_FILE, default={"last_number": 0})
    next_number = int(state.get("last_number", 0)) + 1
    write_json(_COUNTER_FILE, {"last_number": next_number})
    return next_number


def generate_ticket_id() -> str:
    number = _next_ticket_number()
    return f"TKT-{number:04d}"


def _status_from_confidence(confidence: int) -> str:
    return "Open" if confidence >= app.confidence_auto_threshold else "Needs Review"


def is_duplicate(
    customer_email: str,
    subject: str,
    issue_summary: str,
    existing_tickets: list[dict],
) -> bool:
    """
    Compare (customer, subject, issue_summary) against existing ticket
    rows (as dicts keyed by column name) using simple text similarity.
    Cheap and dependency-free; swap in a smarter matcher later if needed.
    """
    candidate = f"{customer_email} {subject} {issue_summary}".lower()
    for row in existing_tickets:
        existing = (
            f"{row.get('Customer ID', '')} {row.get('Issue Summary', '')} "
            f"{row.get('Product', '')} {row.get('Sub Module', '')}"
        ).lower()
        # Also directly compare stored customer email if the sheet has it
        # in the "Customer" column value.
        existing_customer = str(row.get("Customer", "")).lower()
        if customer_email.lower() not in existing_customer and customer_email.lower() not in existing:
            continue
        ratio = difflib.SequenceMatcher(None, candidate, existing).ratio()
        if ratio >= _SIMILARITY_THRESHOLD:
            return True
    return False


def build_ticket(
    raw: RawEmail,
    deterministic: DeterministicFields,
    analysis: AnalysisResult,
    duplicate: bool = False,
) -> Ticket:
    status = "Duplicate" if duplicate else _status_from_confidence(analysis.confidence)

    return Ticket(
        ticket_id=generate_ticket_id(),
        date=deterministic.date_str,
        customer=deterministic.customer_name,
        customer_id=deterministic.customer_id,
        product=analysis.product,
        sub_module=analysis.sub_module,
        screen_page=analysis.screen_page,
        issue_type=analysis.issue_type,
        issue_summary=analysis.issue_summary,
        priority=analysis.priority,
        attachment=attachment_status(raw),
        status=status,
        assigned_to="",
        confidence=analysis.confidence,
        email_message_id=raw.message_id,
        processed_time=datetime.now().strftime("%d-%b-%Y %H:%M"),
    )
