"""Automated verification script for all questions in demo/script.md (LLM disabled)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval.run_eval import load_full_workspace  # noqa: E402

from clausio.answer import compose_answer  # noqa: E402
from clausio.infer import Engine  # noqa: E402
from clausio.question import compile_question  # noqa: E402


def main() -> None:
    """Run all demo queries end-to-end and assert expected verdicts and citations."""
    kb, ont, specs = load_full_workspace()
    eng = Engine(kb, ontology=ont)

    cases = [
        (
            "What is the fee for inspecting an evaluated End-Semester Examination answer script?",
            "value",
            False,
            {"7.1"},
        ),
        (
            "What if my attendance is 68% and I obtain Dean-approved Medical Leave — will I be allowed to take the End-Semester Exam?",
            "yes",
            False,
            {"4.3"},
        ),
        (
            "Am I eligible to appear in the End-Semester Exam with 58% actual attendance and approved Medical Leave?",
            "no",
            False,
            {"4.5"},
        ),
        (
            "Why can I not register for 28 credits with a CGPA of 8.20?",
            "no",
            False,
            {"2.2", "2.3"},
        ),
        (
            "What do I need to access a High-Risk Wet/Hardware Lab during weekday hours?",
            "value",
            False,
            {"2.2"},
        ),
        (
            "Can I entr the High-Rsk Lab alne if I have Safty Certificaton?",
            "no",
            False,
            {"2.3"},
        ),
        (
            "Which bank account number should tuition fees be wired to?",
            "abstain",
            True,
            set(),
        ),
    ]

    for idx, (question, exp_verdict, exp_abstain, exp_clauses) in enumerate(cases, start=1):
        cq = compile_question(question, ont, specs, kb=kb, use_fuzzy=True)
        card = compose_answer(cq, eng)
        got_clauses = {c.clause_id for c in card.citations if c.clause_id}
        assert card.verdict == exp_verdict, (
            f"Demo #{idx} verdict mismatch: {card.verdict} != {exp_verdict}"
        )
        assert card.abstained is exp_abstain, f"Demo #{idx} abstained mismatch"
        if exp_clauses:
            assert got_clauses & exp_clauses, (
                f"Demo #{idx} expected clause in {exp_clauses}, got {got_clauses}"
            )
        assert card.llm_rephrased is None
        print(
            f"[PASS #{idx}] verdict={card.verdict} clauses={sorted(got_clauses)} | {card.one_line_answer}"
        )

    print("All 7 live demo queries verified cleanly (LLM disabled).")


if __name__ == "__main__":
    main()
