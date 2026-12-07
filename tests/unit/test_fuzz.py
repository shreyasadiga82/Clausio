"""Deterministic fuzzing tests ensuring DSL parser and question compiler never crash."""

from __future__ import annotations

import contextlib
import random
import string

from clausio.kb import DSLParseError, KBStore, Ontology, parse_program, parse_rules
from clausio.question import ConceptTrie, compile_question, load_intent_specs

_ALPHABET = string.ascii_letters + string.digits + " \t\n.,;:!?()[]{}<>==+-*/_'\"%@#$^&~`|\\/"


def _rand_text(rng: random.Random, min_len: int = 0, max_len: int = 160) -> str:
    n = rng.randint(min_len, max_len)
    return "".join(rng.choice(_ALPHABET) for _ in range(n))


def test_fuzz_dsl_parser_never_crashes() -> None:
    """Fuzz parse_rules and parse_program with malformed/random text; only DSLParseError allowed."""
    rng = random.Random(42)
    adversarial_cases = [
        "",
        "   \n\n# only comments\n",
        "rule",
        "rule R1:\n  IF\n  THEN",
        "rule R1 priority=abc:\n  IF a(X) THEN b(X)",
        'rule R1 source="unterminated\n  IF a(X) THEN b(X)',
        "rule R2:\n  IF count(X, p(X, Y, Z) THEN out(X)",
        "fact F1:\n  no_period(123)",
        "rule R3:\n  IF X is 1 + * 2 THEN out(X)",
        "rule R4:\n  IF attendance(S, (((A))) THEN ok(S)",
    ]
    for _ in range(300):
        adversarial_cases.append(_rand_text(rng, 0, 180))
    for _ in range(100):
        # Semi-valid prefixes corrupted mid-clause
        adversarial_cases.append(
            f"rule RF_{rng.randint(1, 999)} priority={rng.randint(-5, 20)}: "
            + f"IF {_rand_text(rng, 2, 40)} THEN {_rand_text(rng, 1, 30)}"
        )

    for sample in adversarial_cases:
        for fn in (parse_rules, parse_program):
            with contextlib.suppress(DSLParseError):
                fn(sample)


def test_fuzz_question_compiler_never_crashes() -> None:
    """Fuzz compile_question with malformed, noisy, empty, and extreme queries."""
    rng = random.Random(2026)
    ont = Ontology.from_directory("ontology")
    specs = load_intent_specs("patterns/intents.yaml")
    kb = KBStore()
    trie = ConceptTrie.from_ontology_and_kb(ontology=ont, kb=kb)

    edge_inputs = [
        "",
        "   ???   ",
        "!!!!////---",
        "attendance " * 80,
        "1/0 /0 99999999999999999999999% INR -9999 lakh",
        "Am I eligible with % and / and CGPA ... ???",
        "\x00\x07\t\nhello",
        "अंतर्राष्ट्रीय 100% ✅",
        "what if why not how much how many " * 6,
    ]
    for _ in range(300):
        edge_inputs.append(_rand_text(rng, 0, 200))

    for q in edge_inputs:
        cq = compile_question(q, ont, specs, kb=kb, trie=trie, use_fuzzy=True)
        assert cq.raw_question == q
        assert isinstance(cq.intent, str) and len(cq.intent) > 0
