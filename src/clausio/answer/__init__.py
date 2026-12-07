"""Deterministic answer composition, confidence scoring, and optional LLM plug-in."""

from clausio.answer.compose import AnswerCard, compose_answer
from clausio.answer.confidence import ConfidenceScore, compute_confidence
from clausio.answer.templates import (
    format_solution_value,
    proof_to_steps,
    render_one_line_answer,
)

__all__ = [
    "AnswerCard",
    "ConfidenceScore",
    "compose_answer",
    "compute_confidence",
    "format_solution_value",
    "proof_to_steps",
    "render_one_line_answer",
]
