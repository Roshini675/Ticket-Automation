"""
sheet_writer.py
----------------
Appends tickets to the "Tickets" worksheet and failures to the
"Failed Emails" worksheet of the configured Google Sheet, using a
service account (gspread). Retries transient API failures up to
config.app.max_retries times with a fixed backoff, per the spec.
"""

from __future__ import annotations

from datetime import datetime

import gspread
from google.oauth2.service_account import Credentials

from config import app, service_account_path, sheets
from logger import get_logger
from ticket_generator import Ticket
from utils import retry_with_backoff

log = get_logger(__name__)

_SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive.file",
]

_TICKET_HEADERS = [
    "Ticket ID", "Date", "Customer", "Customer ID", "Product", "Sub Module",
    "Screen/Page", "Issue Type", "Issue Summary", "Priority", "Attachment",
    "Status", "Assigned To", "Confidence", "Email Message ID", "Processed Time",
]

_FAILED_HEADERS = ["Email Message ID", "Subject", "Sender", "Reason", "Failed Time"]


class SheetWriter:
    def __init__(self) -> None:
        self._client: gspread.Client | None = None
        self._spreadsheet: gspread.Spreadsheet | None = None

    def connect(self) -> None:
        creds = Credentials.from_service_account_file(service_account_path(), scopes=_SCOPES)
        self._client = gspread.authorize(creds)
        self._spreadsheet = self._client.open_by_key(sheets.spreadsheet_id)
        self._ensure_worksheet(sheets.tickets_worksheet, _TICKET_HEADERS)
        self._ensure_worksheet(sheets.failed_worksheet, _FAILED_HEADERS)

    def _ensure_worksheet(self, title: str, headers: list[str]) -> gspread.Worksheet:
        assert self._spreadsheet is not None
        try:
            ws = self._spreadsheet.worksheet(title)
        except gspread.WorksheetNotFound:
            ws = self._spreadsheet.add_worksheet(title=title, rows=1000, cols=len(headers))
            ws.append_row(headers)
        return ws

    @retry_with_backoff(
        max_retries=app.max_retries,
        backoff_seconds=app.retry_backoff_seconds,
        exceptions=(gspread.exceptions.APIError, ConnectionError, TimeoutError),
    )
    def append_ticket(self, ticket: Ticket) -> None:
        assert self._spreadsheet is not None
        ws = self._spreadsheet.worksheet(sheets.tickets_worksheet)
        ws.append_row(ticket.as_row(), value_input_option="USER_ENTERED")
        log.info(f"Google Sheet Updated ({ticket.ticket_id})")

    @retry_with_backoff(
        max_retries=app.max_retries,
        backoff_seconds=app.retry_backoff_seconds,
        exceptions=(gspread.exceptions.APIError, ConnectionError, TimeoutError),
    )
    def append_failed(self, message_id: str, subject: str, sender: str, reason: str) -> None:
        assert self._spreadsheet is not None
        ws = self._spreadsheet.worksheet(sheets.failed_worksheet)
        row = [message_id, subject, sender, reason, datetime.now().strftime("%d-%b-%Y %H:%M")]
        ws.append_row(row, value_input_option="USER_ENTERED")
        log.info(f"Logged failed email to Failed Emails sheet: {message_id}")

    def fetch_existing_tickets(self) -> list[dict]:
        """Return all ticket rows as list of dicts, for duplicate checking."""
        assert self._spreadsheet is not None
        ws = self._spreadsheet.worksheet(sheets.tickets_worksheet)
        return ws.get_all_records()

    def fetch_failed_message_ids(self) -> set[str]:
        """Return failures already logged, so scheduled retries do not spam the sheet."""
        assert self._spreadsheet is not None
        ws = self._spreadsheet.worksheet(sheets.failed_worksheet)
        return {
            str(row.get("Email Message ID", "")).strip()
            for row in ws.get_all_records()
            if str(row.get("Email Message ID", "")).strip()
        }

    def has_ticket_for_message_id(self, message_id: str, existing_tickets: list[dict]) -> bool:
        """Avoid adding a second ticket if a previous run appended it but could not mark Gmail."""
        return any(
            str(row.get("Email Message ID", "")).strip() == message_id
            for row in existing_tickets
        )

    def __enter__(self) -> "SheetWriter":
        self.connect()
        return self

    def __exit__(self, *exc_info: object) -> None:
        pass  # gspread uses HTTP, nothing to close
