# Clausio Viva Preparation Guide (40 Q&A)

Each answer below is strictly concise (`<= 3` lines) and grounded in the implemented system and verified metrics (`LLM: OFF`).

1. **Q: What problem does Clausio solve?**
   Clausio answers regulatory, financial, and conduct questions over uploaded `DOCX`/`PDF`/`TXT` documents using deterministic symbolic reasoning instead of probabilistic text generation. Every answer includes explicit clause citations, proof trees, calibrated confidence, or fail-safe abstention.

2. **Q: Why prohibit NLP, RAG, embeddings, and LLMs in the core pipeline?**
   In normative compliance domains, approximate vector similarity drops negation (`"not permitted"`), confuses numeric comparators (`< 60%` vs `>= 65%`), and misses cross-page defeasible overrides. Symbolic Knowledge Representation guarantees deterministic repeatability, inspectable proofs, and zero core hallucination.

3. **Q: How is zero-NLP/zero-LLM enforced technically?**
   An automated dependency guard test verifies that forbidden packages (`spacy`, `nltk`, `transformers`, `sentence_transformers`, `langchain`, `chromadb`, `faiss`, `rank_bm25`, `sklearn`) are absent and unimported. The isolated OpenAI-compatible local rephraser in `answer/llm_adapter.py` is **OFF by default** and bypassed in all evaluation benchmarks.

4. **Q: What happens when a document is ingested?**
   `ingest/` parses `DOCX` XML styles/tables, `PDF` layouts via `pdfplumber`, and structured `TXT` headings into a normalized hierarchy of sections, numbered `Clause` nodes, `TableData` grids (resolving merged cells), and cross-reference links (`"subject to Clause 4.3"`). All downstream KB items store immutable `Provenance(doc_id, page, clause_id, span_text)`.

5. **Q: How are unseen documents processed without per-document hardcoding?**
   `extract/universal.py` (`UniversalClauseCompiler`) applies a deterministic normative grammar over modal verbs (`shall`, `must`, `may`, `prohibited`), condition markers (`if`, `unless`, `subject to`), comparators (`>=`, `between`, `exceeds`), defined terms, and table rows. `kb/bootstrap.py` automatically induces ontology concepts, units, and synonyms from the extracted rules and document structure.

6. **Q: What distinguishes Curated Packs from the Universal Clause Compiler?**
   Curated packs (`patterns/examples/`, `rules/examples/`) add canonical multi-clause bridge predicates for the three sample policy documents, whereas the Universal Clause Compiler runs purely on grammatical structure with zero document-specific files. In Ablation `(G)-(H)`, Universal Compiler Only holds `81.2%` on unseen Held-Out docs while Curated Packs Only collapses from `93.7%` (Dev) to `6.2%` (Held-Out).

7. **Q: What does the Concept Induction engine do after extraction?**
   `induce_ontology_from_document` inspects body predicates (askable student/user inputs), head predicates (derivable outcomes), `CompareLiteral`/`BetweenLiteral` unit types (`%`, `INR`, `days`), defined terms, and table column headers. It also preserves explicit numeric `NumTerm` predicates so numeric slots like `active_backlogs` are never downgraded to booleans.

8. **Q: How are units and currency values normalized?**
   `extract/numeric.py` normalizes `%`, Indian lakh/crore (`INR 1,50,000`), durations (`days`, `hours`, `months`), 24-hour times, and CGPA points at ingestion and query time. Comparators normalize phrasing such as `"at least"`, `"not less than"`, `"exceeds"`, and `"lies within"` into typed numeric intervals.

9. **Q: How is the Knowledge Base formally represented?**
   Knowledge lives in `KBStore` as typed `Fact` assertions, `Rule` clauses (`IF ... THEN ...` supporting positive/negative literals, comparisons, `between`, arithmetic, and aggregates), and an `Ontology` DAG supporting transitive `is-a` closure (`ug_student -> student`). Indexed hash maps key facts and rule heads for constant-time lookup.

10. **Q: How does the Rule DSL work and how is it validated?**
    `kb/dsl.py` uses a deterministic lexer and recursive-descent parser for human-editable `rule <ID> [kind=strict|defeasible] [priority=N] [exception_of=ID] ...` syntax with line-accurate error spans. `kb/validate.py` statically checks undefined predicates, arity mismatches, priority conflicts, and cyclic rules prior to committing edits.

11. **Q: What search and unification algorithms power the inference engine?**
    `infer/unify.py` implements Robinson unification with variable standardization apart (`rename_rule`) and an occurs check preventing circular infinite terms. `infer/backward.py` executes depth-bounded tabled SLD resolution (`SLG`-inspired memoization) alongside `infer/forward.py` semi-naive fixpoint materialization.

12. **Q: Why is tabling (`infer/tabling.py`) needed in backward chaining?**
    Transitive cross-references and recursive definitions (such as `ancestor` or cyclic policy cross-links) would loop infinitely under naive top-down SLD search. Tabling caches active subgoals and intermediate answers, guaranteeing polynomial termination and cycle detection.

13. **Q: How does Clausio handle Negation as Failure (NAF)?**
    Negated body literals (`NOT pred(...)`) use stratified Negation as Failure over a dependency graph checking for negative cycles. A `NOT atom` literal succeeds only if the subgoal evaluates cleanly to unknown/false without ungrounded unsafe bindings.

14. **Q: How does Clausio resolve contradictions and policy exceptions?**
    `infer/defeasible.py` implements Nute-style defeasible logic across candidate derivations: (1) explicit `exception_of` links evaluated in descending priority order (matching predicate and subject prefix so multi-slot predicates like `scholarship_eligible(S, tier, amt)` defeat properly), (2) `strict` rules defeating `defeasible` rules, and (3) higher integer `priority` defeating lower priority.

15. **Q: What happens when two equal-priority conflicting rules both fire?**
    If neither rule defeats the other via `strict`, `priority`, or `exception_of`, `resolve_defeasible` surfaces both derivations and emits `answer="conflict"` plus conflict messages. The strict scorer only marks `"conflict"` correct when a benchmark question genuinely expects a conflict.

16. **Q: How does the Inference Engine handle arithmetic and table aggregations?**
    `infer/builtins.py` evaluates binary arithmetic expressions (`A + B`, `D - 15`) and range bounds deterministically during backward chaining. Aggregation literals (`SUM`, `COUNT`, `MIN`, `MAX`) collect unique matching bindings from tabled subgoal answers.

17. **Q: How does "Why-Not" debugging identify why a rule failed?**
    `infer/whynot.py` inspects every rule for the target head predicate and evaluates body literals left-to-right, distinguishing **failing premises** (e.g., `8.20 cgpa >= 8.50` failed at premise #3) from **defeated derivations** overridden by a higher-priority exception rule. Phase 13 exposes this per-rule interactively via `POST /explain/rule`.

18. **Q: How does Clausio detect missing information rather than guessing `No`?**
    `infer/abduce.py` collects unbound `askable` concepts when backward chaining fails under closed-world assumptions and identifies minimal sets of missing facts whose addition would enable a proof. If missing facts could alter the outcome, Clausio returns `verdict="need_info"` with a targeted clarification prompt.

19. **Q: How does counterfactual / "What-If" reasoning work?**
    `infer/counterfactual.py` injects temporary hypothetical `Fact` overrides into an isolated reasoning pass without mutating the persistent `KBStore`. Comparing baseline vs hypothetical derivations yields the exact verdict delta, newly triggered exceptions, and modified proof tree.

20. **Q: How does the numeric Requirement Solver find minimum/maximum thresholds?**
    `infer/solver.py` traverses backward-chained rule paths to collect linear numeric and `between` constraints on the target askable variable and back-propagates closed intervals (`[low, high]`). Solving those interval intersections yields exact minimal qualifying scores or maximum ceilings (e.g., minimum CGPA required).

21. **Q: How does the Consistency Checker find KB contradictions proactively?**
    `infer/consistency.py` generates synthetic boundary test scenarios across rules sharing conflicting heads at equal priority or unsatisfiable constraints (`A >= 75 AND A < 60`). It reports ambiguous equal-priority rule pairs, unreachable subsumed rules, and missing exception links.

22. **Q: How are user questions compiled without an NLP parser?**
    `question/` normalizes punctuation/case/quantities, scans tokens using a longest-match Aho-Corasick-style `ConceptTrie`, applies bounded Damerau-Levenshtein edit distance (`<= 2` edits depending on word length) for typos, classifies intent via scored cue sets (`12` intents), and binds adjacent quantities to typed concept slots.

23. **Q: How does multi-turn dialogue state work safely without hurting abstention?**
    `question/dialogue.py` accumulates user facts and tracks `last_goal_predicate`, `last_metric_predicate`, and `last_intent` across turns. Goal inheritance triggers **only** on explicit follow-up cues (`"and if my attendance were 80?"`), pronoun updates (`"what if it is 78?"`), or bare scenario fragments—never on unrelated out-of-scope WH-questions.

24. **Q: How does Cross-Document Comparison work in Phase 13?**
    `answer/compose.py` detects multi-policy comparison/superlative questions (`"Which policy has the higher penalty?"`), evaluates matching numeric rules and facts across all ingested `doc_id`s, ranks extrema deterministically, and returns a single verifiable comparison card citing every contributing document and clause.

25. **Q: How does Exact Citation Span Highlighting work in the UI?**
    Every cited rule or fact carries `span_text` from the ingested document alongside `clause_id` and `page`. Clicking any citation badge opens `SourceViewerDrawer`, which matches and wraps the exact cited sentence in `<mark id="clausio-highlighted-span">` and smoothly scrolls it into view.

26. **Q: How does "Teach Clausio" support interactive human-in-the-loop rule editing?**
    `POST /rules/teach` parses and statically validates a user-authored Rule DSL rule (`priority`, `kind`, `exception_of`), updates the live KB and ontology, and re-evaluates the active question. The Ask UI renders side-by-side **Before vs After** answer cards highlighting verdict and proof deltas.

27. **Q: How is answer confidence calibrated mathematically?**
    `answer/confidence.py` computes a deterministic score from concept-match quality (`exact` vs fuzzy edit distance), extraction `source_confidence`, proof-tree depth penalty, assumptions count penalty, defeasible override complexity, and unresolved conflicts. High penalties map low-evidence paths to `Medium`/`Low` bands or trigger thresholded abstention.

28. **Q: Why is Two-Sided Abstention evaluated explicitly?**
    Measuring only abstain recall ignores false abstentions on answerable questions, while ignoring abstention rewards guessing. Strict Evaluation v2 tracks both abstention recall (`100.0%` on Dev & Held-Out) and wrong-confident errors (`High`-band wrong answers: `0.79%` Dev, `0.00%` Held-Out & Paraphrase).

29. **Q: Why did Phase 12 replace the Phase 7-9 evaluator with Strict Evaluation v2?**
    Review findings showed that counting `conflict` as passing for yes/no answers, passing on any overlapping number, and judging solely against in-sample dev rules inflated in-sample numbers (`96.83%`). Strict Evaluation v2 gates on exact verdict (unless gold expects `conflict`), ALL expected magnitudes (`+-0.5%` excluding clause/rule IDs), key-fact substrings, and Clause F1 across three SHA-256 frozen splits.

30. **Q: What are the headline metrics across all three frozen splits?**
    Under strict scoring with LLM disabled (`eval.run_eval`): **Dev (`126`)**: `94.44%` accuracy (`95% CI [90.5%, 98.4%]`, `0.837` Clause F1, `0.79%` wrong-conf); **Held-Out (`64`)**: `81.25%` (`95% CI [71.9%, 90.6%]`, `0.792` Clause F1, `0.00%` wrong-conf); **Paraphrase (`66`)**: `89.39%` (`95% CI [81.8%, 95.5%]`, `0.788` Clause F1, `0.00%` wrong-conf).

31. **Q: Why is Held-Out accuracy 81.25% overall, and which documents succeed or fail?**
    Structured policy documents extract reliably under pure universal rules and induced concepts: `hr_leave_attendance_policy` achieves `100.0%` (`16/16`), `bank_loan_terms` achieves `100.0%` (`16/16`), and `library_equipment_policy` achieves `75.0%` (`12/16`). Unstructured unnumbered rubric prose (`assignment_aid201a_spec`, `50.0%`, `8/16`) accounts for most remaining citation and lookup misses.

32. **Q: What proves the logical inference engine—not lookup templates—drives accuracy?**
    Ablation `(C) No Inference (Lookup Only)` collapses Dev accuracy by `-65.9%` (`94.4% -> 28.6%`), Held-Out to `28.1%`, and Paraphrase to `24.2%`. Removing defeasible priorities `(D)` drops Dev by `-7.9%` and Paraphrase by `-9.1%`, while removing fuzzy matching `(B)` drops Dev by `-4.8%` on typo robustness.

33. **Q: How does Clausio scale to very large rule bases?**
    Predicate-arity indexing in `KBStore` yields near-constant indexed query time across three orders of magnitude: `100` rules (`0.367 ms`), `1,000` rules (`0.389 ms`), `10,000` rules (`0.541 ms`), and `100,000` rules (`0.383 ms`, `1.66 s` index build). End-to-end 3-doc QA compilation + inference + composition achieves `93.80 ms` mean and `239.80 ms` p95 latency (`< 300 ms`).

34. **Q: Why does Demo Mode default to single-port execution with no login?**
    Evaluators and grading scripts need immediate offline inspection on a fresh clone. `create_app()` defaults to `require_auth=False, preload_corpus=True` and serves the built React UI from FastAPI on port `8000` (`start.ps1` / `start.sh`), while full RBAC/OTP/OAuth auth stays cleanly opt-in via `CLAUSIO_AUTH=on`.

35. **Q: How do you protect against tampering or overfitting evaluation datasets?**
    `data/gold/`, `data/heldout/`, and `data/eval/` contain immutable `FROZEN.sha256` digests verified by `tests/unit/test_frozen_hashes.py`. Any change to a question, expected verdict, or expected proof clause fails CI immediately.

36. **Q: How does Clausio handle Indian numbering and unit edge cases?**
    Slot tokenization avoids splitting thousands/lakh separators (`15,00,000` -> `1500000.0`) inside `_SEGMENT_SPLIT_RE` while separating numeric rule quotes (`exceeds 10 days`) from scenario facts. Duration and currency compatibility checks prevent mismatched units (`%` vs `INR` vs `days`) from binding wrong slots.

37. **Q: What happens when Clause F1 is 0.837 instead of 1.000 on Dev?**
    Many rules compile multi-clause conditions such as sub-clauses `(a), (b), (c)` into one rule citing parent Clause `3.3`, whereas gold expects `['3.3', '(a)', '(b)', '(c)']` separately. Since every answer citation lists the true parent clause cleanly without over-citing unrelated paragraphs, precision stays high while recall reflects consolidated rule provenance.

38. **Q: What caused the single High-confidence wrong answer in Dev (`schol_24`)?**
    In `schol_24`, the user omitted their backlog count while asking why they failed Tier 2 with `CGPA 8.00` and `INR 6,50,000`. Why-not evaluated Tier 2 rule premises left-to-right and reported the earlier missing premise `active_backlogs(me, 0)` cleanly rather than advancing to `family_income <= 600000`.

39. **Q: What security and resource limits protect the upload and API pipeline?**
    `api/routes/` caps uploads at `20 MB` (`413`), rejects empty files (`400`) and malformed payloads (`400`), sanitizes document IDs, and prevents cross-session leakage in multi-user auth mode (`user.id:session_id`). Static validation rejects arbitrary code execution because Rule DSL is a pure declarative AST without `eval`.

40. **Q: Which Course Outcomes (`AID201A` CO-1 to CO-5) does Clausio satisfy?**
    CO-1 (theorem-proving search formulation), CO-2 (formal Rule DSL + induced ontology KR), CO-3 (unification, tabled SLD, stratified NAF, Nute defeasible reasoning), CO-4 (abduction, why-not, interval CSP solver, proof explainability), and CO-5 (strict multi-split evaluation, ablations, `100k`-rule scaling, and full engineering QA).
