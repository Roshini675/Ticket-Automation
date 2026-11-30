"""
ai_analyzer.py
--------------
Single entry point: analyze_email(email_text) -> AnalysisResult.

The rest of the project only ever calls analyze_email(). Internally
this module picks a provider (Gemini today; OpenRouter / Ollama /
Claude / OpenAI as drop-in swaps controlled entirely by config.llm.provider)
so switching providers never touches any other module.

Only the email BODY should ever be passed here — never attachments.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from config import app, llm
from logger import get_logger

log = get_logger(__name__)


@dataclass
class AnalysisResult:
    product: str
    sub_module: str
    screen_page: str
    issue_type: str
    issue_summary: str
    priority: str
    confidence: int


_REQUIRED_FIELDS = [
    "product",
    "sub_module",
    "screen_page",
    "issue_type",
    "issue_summary",
    "priority",
    "confidence",
]


def _load_prompt(email_body: str) -> str:
    template = app.prompt_path.read_text(encoding="utf-8")
    return template.replace("{EMAIL_BODY}", email_body)


def _extract_json(text: str) -> dict:
    """LLMs sometimes wrap JSON in prose or code fences despite instructions.
    Pull out the first {...} block defensively."""
    text = text.strip()
    text = re.sub(r"^```json|^```|```$", "", text, flags=re.MULTILINE).strip()
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise ValueError(f"No JSON object found in LLM response: {text[:200]!r}")
    return json.loads(match.group(0))


def _validate(parsed: dict) -> AnalysisResult:
    missing = [f for f in _REQUIRED_FIELDS if f not in parsed]
    if missing:
        raise ValueError(f"LLM response missing fields: {missing}")

    confidence = parsed["confidence"]
    try:
        confidence = int(confidence)
    except (TypeError, ValueError):
        confidence = 0
    confidence = max(0, min(100, confidence))

    return AnalysisResult(
        product=str(parsed.get("product", "")).strip(),
        sub_module=str(parsed.get("sub_module", "")).strip(),
        screen_page=str(parsed.get("screen_page", "")).strip(),
        issue_type=str(parsed.get("issue_type", "")).strip(),
        issue_summary=str(parsed.get("issue_summary", "")).strip(),
        priority=str(parsed.get("priority", "")).strip(),
        confidence=confidence,
    )


# --------------------------------------------------------------------------
# Provider implementations. Each takes the fully-rendered prompt and
# returns the raw text response from the model.
# --------------------------------------------------------------------------

def _call_gemini(prompt: str) -> str:
    import google.generativeai as genai

    genai.configure(api_key=llm.gemini_api_key)
    model = genai.GenerativeModel(llm.gemini_model)
    response = model.generate_content(prompt)
    return response.text


def _call_openrouter(prompt: str) -> str:
    import requests

    resp = requests.post(
        "https://openrouter.ai/api/v1/chat/completions",
        headers={"Authorization": f"Bearer {llm.openrouter_api_key}"},
        json={
            "model": llm.openrouter_model,
            "messages": [{"role": "user", "content": prompt}],
        },
        timeout=60,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


def _call_ollama(prompt: str) -> str:
    import requests

    resp = requests.post(
        f"{llm.ollama_host}/api/generate",
        json={"model": llm.ollama_model, "prompt": prompt, "stream": False},
        timeout=120,
    )
    resp.raise_for_status()
    return resp.json()["response"]


def _call_claude(prompt: str) -> str:
    import anthropic

    client = anthropic.Anthropic(api_key=llm.anthropic_api_key)
    message = client.messages.create(
        model=llm.claude_model,
        max_tokens=500,
        messages=[{"role": "user", "content": prompt}],
    )
    return "".join(block.text for block in message.content if block.type == "text")


def _call_openai(prompt: str) -> str:
    from openai import OpenAI

    client = OpenAI(api_key=llm.openai_api_key)
    completion = client.chat.completions.create(
        model=llm.openai_model,
        messages=[{"role": "user", "content": prompt}],
    )
    return completion.choices[0].message.content or ""


_PROVIDERS = {
    "gemini": _call_gemini,
    "openrouter": _call_openrouter,
    "ollama": _call_ollama,
    "claude": _call_claude,
    "openai": _call_openai,
}


def analyze_email(email_text: str) -> AnalysisResult:
    """
    Send the email body to the configured LLM provider and return a
    validated AnalysisResult. Raises on failure — callers (main.py)
    are responsible for catching this and routing the email to the
    Failed Emails sheet.
    """
    provider_name = llm.provider
    call_fn = _PROVIDERS.get(provider_name)
    if call_fn is None:
        raise ValueError(
            f"Unknown LLM_PROVIDER '{provider_name}'. "
            f"Valid options: {', '.join(_PROVIDERS)}"
        )

    prompt = _load_prompt(email_text)
    log.info(f"Sending email body to LLM (provider={provider_name})")
    raw_response = call_fn(prompt)
    parsed = _extract_json(raw_response)
    result = _validate(parsed)
    log.info(
        f"AI analysis complete: product={result.product!r} "
        f"issue_type={result.issue_type!r} confidence={result.confidence}"
    )
    return result
