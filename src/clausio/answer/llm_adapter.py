"""Optional, OFF-BY-DEFAULT local OpenAI-compatible LLM rephraser (never in reasoning)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from clausio.answer.compose import AnswerCard


class LLMConfig(BaseModel):
    """Configuration for the optional local LLM rephrasing plug-in."""

    enabled: bool = False
    base_url: str = "http://127.0.0.1:11434/v1"
    model: str = "llama3.2"
    timeout_seconds: float = 5.0


def rephrase_answer_card(card: AnswerCard, config: LLMConfig | None = None) -> str | None:
    """Optionally rephrase a *finished* deterministic AnswerCard via a local LLM.

    Hard constraints:
    - Disabled by default (`config.enabled == False` returns None immediately).
    - Never sees the raw user question or raw documents; receives only the finished verdict,
      one-line deterministic answer, and citation IDs.
    - Any connection failure, timeout, or missing `httpx` silently returns None.
    """
    cfg = config or LLMConfig()
    if not cfg.enabled:
        return None
    if card.abstained:
        return None

    try:
        import httpx  # Lazy optional import so core never requires httpx
    except ImportError:
        return None

    citations_str = ", ".join(
        f"{c.doc_id} Clause {c.clause_id} (p.{c.page})" for c in card.citations
    )
    prompt = (
        "Rephrase the following verified logical answer into one clear, polite sentence "
        "without adding or altering any facts, numbers, or citations:\n"
        f"Verdict: {card.verdict}\n"
        f"Answer: {card.one_line_answer}\n"
        f"Citations: {citations_str or 'none'}"
    )
    payload: dict[str, Any] = {
        "model": cfg.model,
        "messages": [
            {
                "role": "system",
                "content": "You only rephrase pre-verified answers. Never invent facts.",
            },
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.0,
    }
    try:
        url = cfg.base_url.rstrip("/") + "/chat/completions"
        with httpx.Client(timeout=cfg.timeout_seconds) as client:
            resp = client.post(url, json=payload)
            if resp.status_code != 200:
                return None
            data = resp.json()
            text = data["choices"][0]["message"]["content"]
            return str(text).strip() if text else None
    except Exception:
        return None
