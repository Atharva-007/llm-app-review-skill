"""Summarise a support ticket thread for the agent dashboard (internal users only)."""
from __future__ import annotations

import logging

import anthropic
from pydantic import BaseModel, ValidationError

from app.config import settings

log = logging.getLogger(__name__)
client = anthropic.Anthropic(timeout=anthropic.Timeout(30.0, connect=5.0), max_retries=2)
PROMPT_VERSION = "ticket-summary.v3"
SYSTEM = (settings.prompts_dir / "ticket-summary.v3.md").read_text(encoding="utf-8")
ALLOWED_SENTIMENT = {"positive", "neutral", "negative"}


class Summary(BaseModel):
    summary: str
    sentiment: str
    next_action: str | None = None


def summarise(thread_text: str, ticket_id: str) -> Summary | None:
    """Return a validated summary, or None so the dashboard shows 'summary unavailable'."""
    if len(thread_text) > settings.max_thread_chars:
        thread_text = thread_text[-settings.max_thread_chars:]
    try:
        resp = client.messages.create(
            model=settings.summary_model_id,
            max_tokens=400,
            temperature=0.2,
            system=SYSTEM,
            messages=[{"role": "user", "content": f"<ticket_thread>\n{thread_text}\n</ticket_thread>"}],
        )
    except (anthropic.APITimeoutError, anthropic.APIConnectionError,
            anthropic.RateLimitError, anthropic.InternalServerError) as exc:
        log.warning("summary unavailable", extra={"ticket": ticket_id, "error": type(exc).__name__})
        return None
    log.info("summary call", extra={
        "ticket": ticket_id, "prompt_version": PROMPT_VERSION, "request_id": resp.id,
        "input_tokens": resp.usage.input_tokens, "output_tokens": resp.usage.output_tokens,
        "stop_reason": resp.stop_reason,
    })
    if resp.stop_reason != "end_turn" or not resp.content:
        return None
    try:
        parsed = Summary.model_validate_json(resp.content[0].text)
    except ValidationError:
        return None
    return parsed if parsed.sentiment in ALLOWED_SENTIMENT else None
