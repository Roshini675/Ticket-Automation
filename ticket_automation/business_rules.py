"""
business_rules.py
------------------
Deterministic extraction. Anything that can be pulled out with regex/
string processing is pulled out here in Python, BEFORE the email goes
to the LLM. This keeps AI usage limited to genuinely contextual
understanding (product/module/issue-type/priority/summary), which is
cheaper, faster, and more reliable than asking the LLM for things
Python already knows for certain.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from email_reader import RawEmail

# Matches things like "CIF2600000536" — adjust the pattern to match your
# real customer-ID scheme.
_CUSTOMER_ID_PATTERN = re.compile(r"\bCIF\d{6,}\b", re.IGNORECASE)


@dataclass
class DeterministicFields:
    customer_id: str
    customer_name: str
    customer_email: str
    subject: str
    date_str: str


def extract_deterministic_fields(raw: RawEmail) -> DeterministicFields:
    customer_id = _extract_customer_id(raw.body) or _extract_customer_id(raw.subject)

    return DeterministicFields(
        customer_id=customer_id or "",
        customer_name=raw.sender_name or raw.sender_email.split("@")[0],
        customer_email=raw.sender_email,
        subject=raw.subject,
        date_str=raw.date.strftime("%d-%b-%Y %H:%M") if raw.date else "",
    )


def _extract_customer_id(text: str) -> str | None:
    if not text:
        return None
    match = _CUSTOMER_ID_PATTERN.search(text)
    return match.group(0).upper() if match else None
