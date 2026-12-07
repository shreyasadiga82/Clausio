# Clausio Confidence & Abstention Model

Clausio computes a deterministic, transparent confidence score $C \in [0, 1]$ for every answer directly from observable structural properties of the question parse and logical proof tree — with zero learned or statistical parameters.

## Formula

$$
C = \text{clip}\!\left( w_{\text{match}} M + w_{\text{src}} S - P_{\text{depth}} - P_{\text{assump}} - P_{\text{defeasible}} - P_{\text{conflict}},\ 0.0,\ 1.0 \right)
$$

where:
1. **Concept Match Quality ($M \in [0, 1]$):** Mean score across matched ontology/KB concepts in the question ($1.0$ for exact trie hits, $1 - \frac{d}{\max(|a|, |b|)}$ for Damerau-Levenshtein fuzzy hits; $0.0$ if no concept matched).
2. **Source Extraction Confidence ($S \in [0, 1]$):** Minimum (weakest-link) extraction confidence across all `Fact` and `Rule` items cited in the winning `ProofNode` tree ($1.0$ for manual/authoritative rules).
3. **Proof Depth Penalty ($P_{\text{depth}}$):**
   $$P_{\text{depth}} = \min\big(0.15,\ 0.02 \cdot \max(0,\ \text{depth} - 2)\big)$$
4. **Assumptions Penalty ($P_{\text{assump}}$):**
   $$P_{\text{assump}} = \min\big(0.30,\ 0.12 \cdot |\text{assumptions}|\big)$$
5. **Defeasible Adjustment ($P_{\text{defeasible}}$):**
   - $0.00$ when only strict rules or facts are used,
   - $0.03$ when defeasible rules apply without override,
   - $0.02$ when an explicit `exception_of` or higher-priority rule cleanly resolves an override.
6. **Conflict Penalty ($P_{\text{conflict}}$):**
   - $0.45$ if equal-priority contradictory conclusions remain unresolved (`answer == "conflict"`), forcing confidence below the High band and highlighting the conflict.

Weights: $w_{\text{match}} = 0.45$, $w_{\text{src}} = 0.55$.

## Confidence Bands
- **High:** $C \ge 0.80$
- **Medium:** $0.50 \le C < 0.80$
- **Low:** $C < 0.50$

## Fail-Safe Abstention Policy
Clausio **abstains** (`verdict = "abstain"`, `"Not found in the document."`) whenever:
1. No ontology/KB concept matched the question (`goal is None`), OR
2. Inference returned `"unknown"` with no provable answer and no abducible missing askable facts, OR
3. Confidence falls below the configurable abstention threshold (`abstention_threshold = 0.45`, configurable in Settings).

When `"unknown"` occurs for a valid mapped goal and `Engine.abduce` finds missing askable facts, Clausio reports `"need_info"` / abstains from guessing and prompts the user specifically for the missing inputs (e.g., *"I need your attendance percentage"*).
