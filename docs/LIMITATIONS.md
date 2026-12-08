# System Limitations & Scope Boundaries

1. **OCR Not Included for Image-Only Scanned PDFs:**
   - PDF text and table extraction relies on `pdfplumber` character streams. Scanned bitmap PDFs without embedded text require external OCR prior to ingestion.
2. **Unstructured Narrative Prose Without Clause Numbering:**
   - In the unseen Held-Out evaluation (`64` questions, `81.25%` overall), structured policy documents (`hr_leave_attendance_policy` `100.0%`, `bank_loan_terms` `100.0%`, `library_equipment_policy` `75.0%`) extract cleanly via the Universal Clause Compiler, whereas unnumbered narrative instructions/rubrics (`assignment_aid201a_spec` `50.0%`) yield lower clause citation alignment.
3. **Rule Synthesis Expressiveness:**
   - Deeply nested hypothetical prose falling outside deterministic modal/condition grammars (`universal.py`) is queued as a review draft in the Review Queue (`extract/review.py`) rather than silently mis-compiled.
4. **Numeric CSP Solver Scope:**
   - [infer/solver.py](../src/clausio/infer/solver.py) solves single-target linear bounds (`>=`, `<=`, `<`, `>`, `between`, scalar arithmetic shifts) deterministically. Arbitrary non-linear multi-variable Diophantine inequalities remain outside scope.
5. **Paraphrase Breadth vs. Fail-Safe Precision Trade-Off:**
   - Concept matching pairs trie longest-match with length-bounded Damerau-Levenshtein edit distance plus induced synonyms; novel idioms sharing zero overlap with document terms cleanly trigger **fail-safe abstention** (`100.0%` abstention recall on Dev & Held-Out; wrong-confident rate `0.79%` Dev, `0.00%` Held-Out & Paraphrase).
6. **Optional Local LLM Adapter:**
   - Isolated strictly in [answer/llm_adapter.py](../src/clausio/answer/llm_adapter.py), **OFF by default**, and never invoked for extraction, retrieval, reasoning, or scoring. When enabled, output is displayed separately as `"LLM-rephrased (not part of reasoning)"`.
