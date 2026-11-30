"""
config.py
---------
Centralized configuration loader. Every other module reads settings
from here instead of touching os.environ directly, so there is exactly
one place that knows about the .env file.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

# Load .env from the project root, if present.
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _get(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _get_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    try:
        return int(raw) if raw is not None else default
    except ValueError:
        return default


@dataclass(frozen=True)
class GmailConfig:
    email: str = field(default_factory=lambda: _get("EMAIL"))
    app_password: str = field(default_factory=lambda: _get("APP_PASSWORD"))
    imap_host: str = field(default_factory=lambda: _get("IMAP_HOST", "imap.gmail.com"))
    imap_port: int = field(default_factory=lambda: _get_int("IMAP_PORT", 993))
    mailbox: str = field(default_factory=lambda: _get("IMAP_MAILBOX", "INBOX"))
    processed_label: str = field(default_factory=lambda: _get("IMAP_PROCESSED_LABEL", "Processed"))


@dataclass(frozen=True)
class LLMConfig:
    provider: str = field(default_factory=lambda: _get("LLM_PROVIDER", "gemini").lower())

    gemini_api_key: str = field(default_factory=lambda: _get("GEMINI_API_KEY"))
    gemini_model: str = field(default_factory=lambda: _get("GEMINI_MODEL", "gemini-2.0-flash"))

    openrouter_api_key: str = field(default_factory=lambda: _get("OPENROUTER_API_KEY"))
    openrouter_model: str = field(default_factory=lambda: _get("OPENROUTER_MODEL"))

    ollama_host: str = field(default_factory=lambda: _get("OLLAMA_HOST", "http://localhost:11434"))
    ollama_model: str = field(default_factory=lambda: _get("OLLAMA_MODEL", "llama3.1"))

    anthropic_api_key: str = field(default_factory=lambda: _get("ANTHROPIC_API_KEY"))
    claude_model: str = field(default_factory=lambda: _get("CLAUDE_MODEL", "claude-sonnet-4-6"))

    openai_api_key: str = field(default_factory=lambda: _get("OPENAI_API_KEY"))
    openai_model: str = field(default_factory=lambda: _get("OPENAI_MODEL", "gpt-4o-mini"))


@dataclass(frozen=True)
class SheetsConfig:
    spreadsheet_id: str = field(default_factory=lambda: _get("SPREADSHEET_ID"))
    service_account_file: str = field(
        default_factory=lambda: _get("GOOGLE_SERVICE_ACCOUNT_FILE", "service_account.json")
    )
    tickets_worksheet: str = field(default_factory=lambda: _get("SHEET_TICKETS", "Tickets"))
    failed_worksheet: str = field(default_factory=lambda: _get("SHEET_FAILED", "Failed Emails"))


@dataclass(frozen=True)
class AppConfig:
    confidence_auto_threshold: int = field(
        default_factory=lambda: _get_int("CONFIDENCE_AUTO_THRESHOLD", 90)
    )
    poll_interval_seconds: int = field(
        default_factory=lambda: _get_int("POLL_INTERVAL_SECONDS", 300)
    )
    max_retries: int = field(default_factory=lambda: _get_int("MAX_RETRIES", 3))
    retry_backoff_seconds: int = field(
        default_factory=lambda: _get_int("RETRY_BACKOFF_SECONDS", 30)
    )
    prompt_path: Path = BASE_DIR / "prompts" / "prompt.txt"
    log_dir: Path = BASE_DIR / "logs"
    state_file: Path = BASE_DIR / "logs" / "processed_ids.json"
    ticket_counter_file: Path = BASE_DIR / "logs" / "ticket_counter.json"


gmail = GmailConfig()
llm = LLMConfig()
sheets = SheetsConfig()
app = AppConfig()


def service_account_path() -> Path:
    """Return the service-account key path relative to this project."""
    path = Path(sheets.service_account_file).expanduser()
    return path if path.is_absolute() else BASE_DIR / path


def validate_runtime_config() -> None:
    """Fail early with actionable errors, without ever exposing secrets."""
    missing: list[str] = []
    for name, value in (
        ("EMAIL", gmail.email),
        ("APP_PASSWORD", gmail.app_password),
        ("SPREADSHEET_ID", sheets.spreadsheet_id),
    ):
        if not value or value.startswith("your-"):
            missing.append(name)

    provider_keys = {
        "gemini": ("GEMINI_API_KEY", llm.gemini_api_key),
        "openrouter": ("OPENROUTER_API_KEY", llm.openrouter_api_key),
        "claude": ("ANTHROPIC_API_KEY", llm.anthropic_api_key),
        "openai": ("OPENAI_API_KEY", llm.openai_api_key),
        "ollama": ("OLLAMA_HOST", llm.ollama_host),
    }
    if llm.provider not in provider_keys:
        raise ValueError(f"Unknown LLM_PROVIDER '{llm.provider}'. Valid options: {', '.join(provider_keys)}")
    provider_key_name, provider_key = provider_keys[llm.provider]
    if not provider_key or provider_key.startswith("your-"):
        missing.append(provider_key_name)
    if not service_account_path().is_file():
        missing.append(f"GOOGLE_SERVICE_ACCOUNT_FILE ({service_account_path()})")

    if missing:
        raise ValueError("Missing or invalid configuration: " + ", ".join(missing))
