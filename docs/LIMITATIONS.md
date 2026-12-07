# System Limitations & Scope Boundaries

1. **OCR Not Included for Image-Only Scanned PDFs:**
   - PDF text and table extraction relies on `pdfplumber` character streams. Scanned bitmap PDFs without embedded text require external OCR before ingestion.
2. **Closed-World Pattern & Ontology Authoring:**
   - Because no statistical NLP/NER/LLM runs in the core path, onboarding an entirely new domain requires supplying domain-specific YAML rules/synonyms (`patterns/*.yaml`, `ontology/*.yaml`) or curated `.rl` bridge rules. The inference engine itself contains zero hardcoded domain vocabulary.
3. **Rule Synthesis Expressiveness:**
   - Free-form natural language prose with highly nested hypothetical sub-clauses that fall outside declarative extraction templates (`patterns/*.yaml`) is flagged in the human review queue (`extract/review.py`) rather than silently mis-compiled.
4. **Numeric CSP Solver Scope:**
   - `infer/solver.py` solves single-target linear bounds (`>=`, `<=`, `<`, `>`, `between`, scalar arithmetic shifts) cleanly. Arbitrary non-linear multi-variable Diophantine inequalities are outside scope.
5. **Semantic Paraphrase Breadth vs. Precision Trade-off:**
   - Concept matching pairs trie longest-match with length-bounded Damerau-Levenshtein edit distance; novel multi-word paraphrases sharing zero lexical overlap with ontology synonyms cleanly trigger **fail-safe abstention** (`abstention_recall = 100.0%` on unanswerable queries, `wrong_confident_rate = 1.59%`).
6. **Optional Local LLM Adapter:**
   - Strictly isolated in `src/clausio/answer/llm_adapter.py`, OFF by default, and never invoked for fact extraction, retrieval, reasoning, or scoring. When enabled against a local OpenAI-compatible server, output is rendered separately with the mandatory `"LLM-rephrased (not part of reasoning)"` label.
