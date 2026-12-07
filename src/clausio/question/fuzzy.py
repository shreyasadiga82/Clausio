"""Damerau-Levenshtein fuzzy concept & keyword matching (no NLP)."""

from __future__ import annotations

from clausio.question.trie import TrieMatch


def damerau_levenshtein(a: str, b: str) -> int:
    """Compute Optimal String Alignment (restricted Damerau-Levenshtein) edit distance."""
    la, lb = len(a), len(b)
    if a == b:
        return 0
    if la == 0:
        return lb
    if lb == 0:
        return la

    d = [[0] * (lb + 1) for _ in range(la + 1)]
    for i in range(la + 1):
        d[i][0] = i
    for j in range(lb + 1):
        d[0][j] = j

    for i in range(1, la + 1):
        for j in range(1, lb + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            best = min(
                d[i - 1][j] + 1,  # deletion
                d[i][j - 1] + 1,  # insertion
                d[i - 1][j - 1] + cost,  # substitution
            )
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                best = min(best, d[i - 2][j - 2] + 1)  # transposition
            d[i][j] = best
    return d[la][lb]


_COMMON_STOP_VERBS: set[str] = {
    "appear",
    "enters",
    "enter",
    "score",
    "scored",
    "maintain",
    "obtains",
    "obtain",
    "submit",
    "submitted",
    "return",
    "returns",
    "pay",
    "pays",
    "paying",
    "apply",
    "cover",
    "covers",
    "receive",
    "receives",
    "taking",
    "take",
    "permit",
    "allows",
    "allow",
    "within",
    "before",
    "after",
    "during",
    "between",
    "below",
    "above",
    "under",
    "without",
}


def max_edit_threshold(length: int) -> int:
    """Length-dependent edit distance threshold f(length) preventing short-word collisions."""
    if length <= 3:
        return 0
    if length <= 6:
        return 1
    if length <= 11:
        return 2
    return 3


def fuzzy_match_concepts(
    tokens: list[str],
    vocabulary: dict[str, list[str]],
    exact_matches: list[TrieMatch],
    max_ngram: int = 3,
) -> list[TrieMatch]:
    """Find fuzzy concept matches over uncovered token spans using Damerau-Levenshtein."""
    covered: set[int] = set()
    for em in exact_matches:
        covered.update(range(em.start_token, em.end_token))

    # Group vocabulary entries by token count for clean n-gram comparison
    vocab_by_len: dict[int, list[tuple[str, list[str]]]] = {}
    for surf, cids in vocabulary.items():
        wc = len(surf.split())
        if 1 <= wc <= max_ngram:
            vocab_by_len.setdefault(wc, []).append((surf, cids))

    fuzzy_hits: list[TrieMatch] = []
    n = len(tokens)
    i = 0
    while i < n:
        if i in covered:
            i += 1
            continue
        best_match: TrieMatch | None = None
        for span_len in range(min(max_ngram, n - i), 0, -1):
            if any((i + k) in covered for k in range(span_len)):
                continue
            cand_phrase = " ".join(tokens[i : i + span_len])
            if cand_phrase.replace(".", "").isdigit() or cand_phrase in _COMMON_STOP_VERBS:
                continue
            limit = max_edit_threshold(len(cand_phrase))
            if limit == 0:
                continue
            for vocab_surf, cids in vocab_by_len.get(span_len, []):
                if abs(len(vocab_surf) - len(cand_phrase)) > limit:
                    continue
                if span_len >= 2:
                    c_words = cand_phrase.split()
                    v_words = vocab_surf.split()
                    if any(
                        (cw.replace(".", "").isdigit() or vw.replace(".", "").isdigit())
                        and cw != vw
                        for cw, vw in zip(c_words, v_words, strict=True)
                    ):
                        continue
                    if any(
                        (min(len(cw), len(vw)) <= 2 and cw != vw)
                        or damerau_levenshtein(cw, vw) > max_edit_threshold(max(len(cw), len(vw)))
                        for cw, vw in zip(c_words, v_words, strict=True)
                    ):
                        continue
                dist = damerau_levenshtein(cand_phrase, vocab_surf)
                if 0 < dist <= limit:
                    score = round(1.0 - dist / max(len(cand_phrase), len(vocab_surf)), 4)
                    if best_match is None or (score, span_len) > (
                        best_match.score,
                        best_match.end_token - best_match.start_token,
                    ):
                        best_match = TrieMatch(
                            surface=vocab_surf,
                            concept_ids=list(cids),
                            start_token=i,
                            end_token=i + span_len,
                            score=score,
                            match_type="fuzzy",
                        )
        if best_match is not None and best_match.score >= 0.65:
            fuzzy_hits.append(best_match)
            covered.update(range(best_match.start_token, best_match.end_token))
            i = best_match.end_token
        else:
            i += 1

    return fuzzy_hits


def fuzzy_correct_keywords(tokens: list[str], keyword_vocab: set[str]) -> list[str]:
    """Correct single-token typos against a closed set of domain-agnostic intent keywords."""
    out: list[str] = []
    sorted_vocab = sorted(keyword_vocab)
    for tok in tokens:
        if tok in keyword_vocab or tok.isdigit() or len(tok) <= 3:
            out.append(tok)
            continue
        limit = max_edit_threshold(len(tok))
        best_kw = tok
        best_dist = limit + 1
        for kw in sorted_vocab:
            if abs(len(kw) - len(tok)) > limit:
                continue
            d = damerau_levenshtein(tok, kw)
            if d < best_dist:
                best_dist = d
                best_kw = kw
        out.append(best_kw if best_dist <= limit else tok)
    return out
