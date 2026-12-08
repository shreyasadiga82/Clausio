"""Deterministic numeric, word-number, ordinal, currency, duration, and range parsing."""

from __future__ import annotations

import re

from pydantic import BaseModel

_ONES: dict[str, int] = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
}

_TENS: dict[str, int] = {
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}

_SCALES: dict[str, int] = {
    "hundred": 100,
    "thousand": 1_000,
    "lakh": 100_000,
    "lakhs": 100_000,
    "crore": 10_000_000,
    "crores": 10_000_000,
}

_ORDINALS: dict[str, int] = {
    "first": 1,
    "second": 2,
    "third": 3,
    "fourth": 4,
    "fifth": 5,
    "sixth": 6,
    "seventh": 7,
    "eighth": 8,
    "ninth": 9,
    "tenth": 10,
    "eleventh": 11,
    "twelfth": 12,
}

_CURRENCY_LAKH_RE = re.compile(
    r"(?:(?:INR|Rs\.?)\s*)?(\d[\d,]*(?:\.\d+)?)\s*(lakhs?|crores?)",
    re.IGNORECASE,
)
_CURRENCY_RE = re.compile(r"(?:INR|Rs\.?)\s*(\d[\d,]*(?:\.\d+)?)", re.IGNORECASE)
_PCT_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(?:%|percent(?:age)?(?:\s+points?)?)", re.IGNORECASE)
_DURATION_RE = re.compile(
    r"(\d[\d,]*(?:\.\d+)?)\s+(?:(?:working|calendar|instructional)\s+)?(hours?|hrs?|days?|weeks?|months?|years?|semesters?)",
    re.IGNORECASE,
)
_ORDINAL_NUM_RE = re.compile(r"\b(\d+)(?:st|nd|rd|th)\b", re.IGNORECASE)
_TIME_RE = re.compile(r"\b\d{1,2}:\d{2}(?:\s*(?:hours?|hrs?|am|pm))?\b", re.IGNORECASE)
_PLAIN_NUM_RE = re.compile(r"(?<![A-Za-z0-9.])(-?\d[\d,]*(?:\.\d+)?)(?![A-Za-z0-9]|\.\d)")

_RANGE_RE = re.compile(
    r"(?:between\s+|from\s+)?(?:(?:INR|Rs\.?)\s*)?(\d[\d,]*(?:\.\d+)?)\s*(%|days?|hours?|months?|years?)?\s+"
    r"(?:and|to|-|–)\s+(?:(?:INR|Rs\.?)\s*)?(\d[\d,]*(?:\.\d+)?)\s*(%|days?|hours?|months?|years?|lakhs?)?",
    re.IGNORECASE,
)

_COMPARATOR_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"\b(?:greater\s+than\s+or\s+equal\s+to|at\s+least|not\s+less\s+than|minimum\s+(?:of)?)\b|>=",
            re.I,
        ),
        ">=",
    ),
    (
        re.compile(
            r"\b(?:less\s+than\s+or\s+equal\s+to|at\s+most|does\s+not\s+exceed|do\s+not\s+exceed|not\s+exceed(?:ing|s)?|no\s+more\s+than|up\s+to|lies?\s+within)\b|<=",
            re.I,
        ),
        "<=",
    ),
    (
        re.compile(
            r"\b(?:strictly\s+below|below|strictly\s+less\s+than|less\s+than|fewer\s+than|under)\b|<(?!=)",
            re.I,
        ),
        "<",
    ),
    (
        re.compile(
            r"\b(?:strictly\s+above|above|more\s+than|greater\s+than|exceeding|exceeds|exceed|beyond|over)\b|>(?!=)",
            re.I,
        ),
        ">",
    ),
    (re.compile(r"\b(?:equal\s+to|exactly)\b|==", re.I), "=="),
]


class ParsedNumber(BaseModel):
    """A numeric value with optional unit extracted from text."""

    value: float
    unit: str | None = None
    raw: str
    start: int
    end: int
    is_ordinal: bool = False


class ParsedRange(BaseModel):
    """A numeric range (low..high) with optional unit extracted from text."""

    low: float
    high: float
    unit: str | None = None
    raw: str
    start: int
    end: int


def parse_word_number(phrase: str) -> float | None:
    """Parse an English word-number phrase (e.g. 'seventy-five', 'two hundred') into a float."""
    cleaned = phrase.strip().lower().replace("-", " ")
    if not cleaned:
        return None
    if cleaned in _ORDINALS:
        return float(_ORDINALS[cleaned])
    tokens = [t for t in cleaned.split() if t != "and"]
    if not tokens:
        return None

    total = 0
    current = 0
    matched_any = False
    for tok in tokens:
        if tok in _ONES:
            current += _ONES[tok]
            matched_any = True
        elif tok in _TENS:
            current += _TENS[tok]
            matched_any = True
        elif tok == "hundred":
            current = (current or 1) * 100
            matched_any = True
        elif tok in _SCALES:
            scale = _SCALES[tok]
            total += (current or 1) * scale
            current = 0
            matched_any = True
        else:
            return None
    return float(total + current) if matched_any else None


def parse_single_number(token_str: str) -> float | None:
    """Parse either a digit string (with commas) or a word-number phrase into a float."""
    s = token_str.strip()
    if not s:
        return None
    digit_m = re.fullmatch(r"-?\d[\d,]*(?:\.\d+)?", s)
    if digit_m:
        return float(s.replace(",", ""))
    ord_m = _ORDINAL_NUM_RE.fullmatch(s)
    if ord_m:
        return float(ord_m.group(1))
    return parse_word_number(s)


def parse_comparator_phrase(text: str) -> str | None:
    """Map an English comparison phrase or symbol to a canonical operator (<, <=, >, >=, ==)."""
    for pattern, op in _COMPARATOR_PATTERNS:
        if pattern.search(text):
            return op
    return None


def extract_ranges(text: str) -> list[ParsedRange]:
    """Extract numeric ranges ('between X and Y', 'X to Y', 'X - Y') from text, ignoring clock times."""
    time_spans = [(tm.start(), tm.end()) for tm in _TIME_RE.finditer(text)]
    ranges: list[ParsedRange] = []
    for m in _RANGE_RE.finditer(text):
        if any(not (m.end() <= ts or m.start() >= te) for ts, te in time_spans):
            continue
        low = float(m.group(1).replace(",", ""))
        high = float(m.group(3).replace(",", ""))
        u1 = m.group(2)
        u2 = m.group(4)
        unit = (u2 or u1 or "").lower() or None
        if unit in {"lakh", "lakhs"}:
            high *= 100_000.0
            unit = "INR"
        elif re.search(r"\b(?:INR|Rs\.?)\b", m.group(0), re.IGNORECASE):
            unit = "INR"
        elif unit and unit.endswith("s") and unit != "hours":
            unit = unit[:-1] + "s"
        ranges.append(
            ParsedRange(
                low=low,
                high=high,
                unit=unit,
                raw=m.group(0),
                start=m.start(),
                end=m.end(),
            )
        )
    return ranges


def extract_numbers(text: str) -> list[ParsedNumber]:
    """Extract numeric literals, word-numbers, ordinals, percentages, currencies, and durations."""
    found: list[ParsedNumber] = []
    occupied: list[tuple[int, int]] = []

    def overlaps(s: int, e: int) -> bool:
        return any(not (e <= os or s >= oe) for os, oe in occupied)

    def add(item: ParsedNumber) -> None:
        if not overlaps(item.start, item.end):
            found.append(item)
            occupied.append((item.start, item.end))

    # 0. Exclude clock times (e.g. "23:00 hours", "01:15 hours") so hour/minute parts are not parsed as scalar quantities
    for tm in _TIME_RE.finditer(text):
        occupied.append((tm.start(), tm.end()))

    # 1. Currency with lakh/crore
    for m in _CURRENCY_LAKH_RE.finditer(text):
        val = float(m.group(1).replace(",", ""))
        scale = 10_000_000.0 if m.group(2).lower().startswith("crore") else 100_000.0
        add(
            ParsedNumber(
                value=val * scale, unit="INR", raw=m.group(0), start=m.start(), end=m.end()
            )
        )

    # 2. Standard INR / Rs currency
    for m in _CURRENCY_RE.finditer(text):
        val = float(m.group(1).replace(",", ""))
        add(ParsedNumber(value=val, unit="INR", raw=m.group(0), start=m.start(), end=m.end()))

    # 3. Percentages
    for m in _PCT_RE.finditer(text):
        val = float(m.group(1).replace(",", ""))
        add(ParsedNumber(value=val, unit="%", raw=m.group(0), start=m.start(), end=m.end()))

    # 4. Durations
    for m in _DURATION_RE.finditer(text):
        val = float(m.group(1).replace(",", ""))
        raw_u = m.group(2).lower()
        unit = (
            "hours"
            if raw_u.startswith("hr") or raw_u.startswith("hour")
            else (raw_u if raw_u.endswith("s") else f"{raw_u}s")
        )
        add(ParsedNumber(value=val, unit=unit, raw=m.group(0), start=m.start(), end=m.end()))

    # 5. Word-number + percent (e.g. "seventy-five percent")
    word_keys = sorted(
        set(_ONES) | set(_TENS) | set(_ORDINALS) | set(_SCALES), key=len, reverse=True
    )
    word_num_alt = "(?:" + "|".join(word_keys) + ")"
    word_pct_re = re.compile(
        rf"\b({word_num_alt}(?:[-\s]+(?:and\s+)?{word_num_alt}){{0,3}})\s+(?:percent|percentage)\b",
        re.IGNORECASE,
    )
    for m in word_pct_re.finditer(text):
        val_opt = parse_word_number(m.group(1))
        if val_opt is not None:
            add(ParsedNumber(value=val_opt, unit="%", raw=m.group(0), start=m.start(), end=m.end()))

    # 6. Numeric ordinals (1st, 8th)
    for m in _ORDINAL_NUM_RE.finditer(text):
        add(
            ParsedNumber(
                value=float(m.group(1)),
                unit=None,
                raw=m.group(0),
                start=m.start(),
                end=m.end(),
                is_ordinal=True,
            )
        )

    # 7. Plain numbers
    for m in _PLAIN_NUM_RE.finditer(text):
        add(
            ParsedNumber(
                value=float(m.group(1).replace(",", "")),
                unit=None,
                raw=m.group(0),
                start=m.start(),
                end=m.end(),
            )
        )

    # 8. Word numbers & word ordinals
    word_keys = sorted(set(_ONES) | set(_TENS) | set(_ORDINALS), key=len, reverse=True)
    word_re = re.compile(
        r"\b((?:" + "|".join(word_keys) + r")(?:[-\s]+(?:" + "|".join(word_keys) + r"))?)\b",
        re.IGNORECASE,
    )
    for m in word_re.finditer(text):
        val_opt = parse_word_number(m.group(1))
        if val_opt is not None:
            is_ord = m.group(1).lower() in _ORDINALS
            add(
                ParsedNumber(
                    value=val_opt,
                    unit=None,
                    raw=m.group(0),
                    start=m.start(),
                    end=m.end(),
                    is_ordinal=is_ord,
                )
            )

    found.sort(key=lambda item: item.start)
    return found
