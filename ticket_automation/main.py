"""
main.py
-------
Entry point. Runs one full pass:

  Read Unread Emails -> Extract Metadata -> Check Attachment ->
  Send Body to LLM -> Receive JSON -> Generate Ticket ->
  Append to Google Sheets -> Mark Email Processed -> Write Logs

Intended to be invoked every 5 minutes by Windows Task Scheduler
(see scheduler.py / README.md for the exact command). Can also be
run directly for a single one-off pass: `python main.py`.
"""

from __future__ import annotations

from ai_analyzer import analyze_email
from business_rules import extract_deterministic_fields
from config import validate_runtime_config
from email_reader import EmailReader, RawEmail
from logger import get_logger
from sheet_writer import SheetWriter
from ticket_generator import build_ticket, is_duplicate

log = get_logger(__name__)


def process_email(
    raw: RawEmail,
    reader: EmailReader,
    writer: SheetWriter,
    existing_tickets: list[dict],
    failed_message_ids: set[str],
) -> None:
    if writer.has_ticket_for_message_id(raw.message_id, existing_tickets):
        log.warning(f"Ticket already exists for {raw.message_id}; marking email processed without appending")
        reader.mark_processed(raw)
        return

    deterministic = extract_deterministic_fields(raw)

    try:
        analysis = analyze_email(raw.body)
    except Exception as exc:  # noqa: BLE001 - any LLM/parsing failure lands here
        log.error(f"LLM analysis failed for {raw.message_id}: {exc}")
        _record_failure(writer, raw, f"LLM failure: {exc}", failed_message_ids)
        return  # do NOT mark as processed — leave it unread for the next run

    duplicate = is_duplicate(
        customer_email=raw.sender_email,
        subject=raw.subject,
        issue_summary=analysis.issue_summary,
        existing_tickets=existing_tickets,
    )
    if duplicate:
        log.info(f"Duplicate detected for {raw.message_id} — marking as Duplicate")

    ticket = build_ticket(raw, deterministic, analysis, duplicate=duplicate)

    try:
        writer.append_ticket(ticket)
    except Exception as exc:  # noqa: BLE001
        log.error(f"Google Sheets update failed for {ticket.ticket_id}: {exc}")
        _record_failure(writer, raw, f"Sheets failure: {exc}", failed_message_ids)
        return  # leave unread; retry next run

    log.info(f"Email {raw.message_id} Processed Successfully -> {ticket.ticket_id}")
    reader.mark_processed(raw)


def _record_failure(
    writer: SheetWriter, raw: RawEmail, reason: str, failed_message_ids: set[str]
) -> None:
    """Failure logging must not hide the original processing error."""
    if raw.message_id in failed_message_ids:
        log.info(f"Failure already logged for {raw.message_id}; leaving email unread for retry")
        return
    try:
        writer.append_failed(raw.message_id, raw.subject, raw.sender_email, reason)
        failed_message_ids.add(raw.message_id)
    except Exception as exc:  # noqa: BLE001
        log.error(f"Could not record failed email {raw.message_id}: {exc}")


def run_once() -> None:
    log.info("Execution Started")
    try:
        validate_runtime_config()
        with EmailReader() as reader, SheetWriter() as writer:
            unread = reader.fetch_unread()
            if not unread:
                log.info("No unread emails found")
                log.info("Execution Completed")
                return

            existing_tickets = writer.fetch_existing_tickets()
            failed_message_ids = writer.fetch_failed_message_ids()

            for raw in unread:
                process_email(raw, reader, writer, existing_tickets, failed_message_ids)
                # Refresh the duplicate-check cache so a ticket created
                # earlier in this same run counts toward later comparisons.
                existing_tickets = writer.fetch_existing_tickets()

        log.info("Execution Completed")
    except Exception as exc:  # noqa: BLE001 - top-level safety net
        log.error(f"Execution failed: {exc}", exc_info=True)


if __name__ == "__main__":
    run_once()
