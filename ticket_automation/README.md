# AI-Powered Support Ticket Automation System

Reads unread support emails from a Gmail inbox, classifies them with a free
LLM (Google Gemini by default), turns each into a structured support ticket,
and appends it to a Google Sheet. Runs unattended on a schedule.

## How it works

```
Gmail Inbox (IMAP, unread)
        |
        v
email_reader.py      -> subject, sender, date, body, attachment Y/N
        |
        v
business_rules.py    -> deterministic fields via regex (customer ID, etc.)
        |
        v
ai_analyzer.py        -> sends ONLY the email body to the LLM, gets back
                          product / sub_module / screen_page / issue_type /
                          priority / issue_summary / confidence as JSON
        |
        v
ticket_generator.py  -> ticket ID (TKT-0001...), duplicate check, status
        |
        v
sheet_writer.py       -> appends a row to the "Tickets" Google Sheet
        |
        v
email_reader.py       -> marks the email Read + applies "Processed" label
```

If the LLM call or the Sheets call fails, the email is logged to the
**Failed Emails** worksheet and left unread so it's retried on the next run.

## 1. Prerequisites

- Python 3.12+
- A Gmail account used for support emails
- A Google Cloud service account with access to Google Sheets + Drive API
- A free Gemini API key (https://aistudio.google.com/app/apikey)

## 2. Install

```bash
cd ticket_automation
python -m venv venv
venv\Scripts\activate          # Windows
pip install -r requirements.txt
```

## 3. Gmail App Password

1. Enable 2-Step Verification on the Gmail account.
2. Go to https://myaccount.google.com/apppasswords
3. Generate an app password for "Mail" and copy it.

## 4. Google Sheets service account

1. In Google Cloud Console, create a project (or reuse one) and enable the
   **Google Sheets API** and **Google Drive API**.
2. Create a **Service Account**, then create a JSON key for it — download it
   and save it in the project folder as `service_account.json`.
3. Open your target Google Sheet and **Share** it with the service account's
   email address (found inside the JSON file, `client_email` field) with
   Editor access.
4. Copy the Spreadsheet ID from its URL:
   `https://docs.google.com/spreadsheets/d/<THIS_PART>/edit`

The app creates the `Tickets` and `Failed Emails` worksheets automatically
(with headers) on first run if they don't already exist.

## 5. Configure

```bash
copy .env.example .env        # Windows
```

Fill in `EMAIL`, `APP_PASSWORD`, `GEMINI_API_KEY`, and `SPREADSHEET_ID` at
minimum. See `.env.example` for every available setting.

## 6. Run once

```bash
python main.py
```

Check `logs/automation.log` for output such as:

```
13-Jul-2026 10:00  Connected Gmail
13-Jul-2026 10:00  Found 3 unread emails
13-Jul-2026 10:00  Email 1 Processed Successfully -> TKT-0001
13-Jul-2026 10:00  Google Sheet Updated (TKT-0001)
13-Jul-2026 10:00  Email Marked Processed
13-Jul-2026 10:00  Execution Completed
```

## 7. Schedule it (every 5 minutes)

**Option A — Windows Task Scheduler (per spec):**

1. Edit `run_task.bat` with the real paths to this folder and your
   `python.exe`.
2. Open Task Scheduler → Create Task → Trigger: "Repeat task every 5
   minutes, for a duration of Indefinitely" → Action: run `run_task.bat`.

**Option B — local polling loop (any OS, good for testing):**

```bash
python scheduler.py
```

Runs `main.py` in-process every `POLL_INTERVAL_SECONDS` (default 300).

## 8. Switching LLM providers

Change one line in `.env`:

```
LLM_PROVIDER=gemini      # or: openrouter | ollama | claude | openai
```

`ai_analyzer.py` is the only file that knows about provider APIs — nothing
else in the project changes when you switch.

## Project layout

```
ticket_automation/
├── main.py                 # orchestrates the full pipeline
├── config.py                # loads and validates .env settings
├── email_reader.py          # IMAP: read, parse, mark-processed
├── attachment_checker.py    # yes/no attachment flag (no OCR/image analysis)
├── ai_analyzer.py           # pluggable LLM call: analyze_email()
├── business_rules.py        # deterministic regex extraction
├── ticket_generator.py      # ticket IDs, duplicate detection, status
├── sheet_writer.py          # Google Sheets read/append with retries
├── logger.py                 # shared logging setup
├── scheduler.py              # optional in-process polling loop
├── utils.py                  # retry decorator, JSON state helpers
├── requirements.txt
├── .env.example
├── run_task.bat              # Windows Task Scheduler entry point
├── prompts/
│   └── prompt.txt            # externalized LLM prompt (editable, no code change)
├── logs/                     # automation.log, processed-ID / ticket-counter state
└── README.md
```

## Notes on design decisions

- **Attachments** are only ever flagged YES/NO. No OCR or image analysis is
  performed (future enhancement, per spec section 17).
- **Confidence threshold** (`CONFIDENCE_AUTO_THRESHOLD`, default 90):
  tickets at or above this are `Open`; below it they're `Needs Review`.
- **Duplicate detection** compares customer + subject + issue summary
  against existing sheet rows using text similarity — see
  `ticket_generator.is_duplicate()`. Swap in a stricter/fuzzier matcher
  there if needed.
- **State persistence**: the ticket counter lives in
  `logs/ticket_counter.json` so restarts never reuse a ticket ID. Gmail's
  own unread/label flags are the source of truth for "already processed" —
  no separate processed-ID file is required.
- **Idempotency on failure**: an email is only marked as read/processed
  *after* both the LLM call and the Sheets append succeed. Any failure
  leaves the email unread so the next scheduled run retries it, and a row
  is added to the Failed Emails sheet either way for visibility.

## Future enhancements (not built — see spec section 17)

Automatic replies, a dashboard, ticket assignment workflow, analytics,
multiple Gmail accounts, database storage, Slack/Teams notifications, OCR,
and image classification. The modular structure (especially
`ai_analyzer.py`'s single `analyze_email()` entry point and
`sheet_writer.py`'s isolated Sheets logic) is intended to make these
additive rather than requiring rewrites.
