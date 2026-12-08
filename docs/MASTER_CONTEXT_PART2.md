# ADDENDUM (MASTER CONTEXT PART 2)

You are the implementation engineer. The lead planner decides architecture; you execute.

**Working rules**
1. **Do not ask questions.** If something is ambiguous, pick the most conservative option, record it in `docs/ASSUMPTIONS.md`, and continue.
2. **Never weaken a test, a gold answer, a threshold or the scorer to make something pass.** Fix the system instead. If a number gets worse after an honest fix, report the worse number.
3. **No hard-coding of any sample document.** No literal sentences, clause numbers, section titles, names or numbers from the sample documents may appear in `src/`. Anything document-specific lives only under `data/`, `patterns/examples/`, `rules/examples/`.
4. All earlier constraints stay: no NLP/RAG/LLM in the core path, provenance on everything, deterministic output, LLM plug-in OFF by default.
5. Every phase ends with: all tests green, `ruff` and `mypy` clean, `tsc` and `vite build` clean, a report in `docs/PHASE_REPORTS/`, and a git commit `phase N: <title>`. Phase reports use **relative** links only (no `file:///C:/...` paths).

**Findings from the review that this part must fix**
- F1. The app boots **empty and behind a login** (`require_auth=True`, `preload_corpus=False`): a user must create an admin account before seeing anything. It is not a demo. Login, OTP e-mail, Google/GitHub OAuth, admin and user-history pages were never part of the plan and add failure points.
- F2. Extraction patterns are **copies of the sample documents' sentences** (for example literal text such as `No-Stacking Rule (Trap A)` and `To renew a Tier 1 scholarship...` in `patterns/corpus_policies.yaml`, plus 194 lines of hand-written bridge rules in `rules/corpus_bridge.rl`). On a new document almost nothing would be extracted. The claim that the system works on "any" document is not yet true.
- F3. The evaluation is **too lenient**: a `conflict` verdict counts as correct for every yes/no question, numeric answers pass if any number overlaps, and text answers pass if only a clause matches. The gold questions, patterns and bridge rules were all written against the same three documents, so 96.8% is an in-sample number, not evidence of generalisation.
- F4. Four known gold failures (acad_16, cond_15, schol_26, cond_17) are unresolved; mean clause F1 is only 0.737.
- F5. Repository hygiene: absolute `file:///C:/Users/...` links in reports, committed TypeScript build-info files, no top-level run instructions for non-Windows, `.env.example` full of unused secrets.
