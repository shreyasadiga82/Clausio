# Clausio Live Demo Script (6 Minutes)

This script demonstrates all core capabilities using the deterministic, zero-NLP/zero-LLM pipeline. Run `python demo/verify_demo.py` beforehand to verify all outputs.

## Minute 0–1: Workspace Ingestion & Extracted KB
1. Launch API (`uvicorn clausio.api.main:app --reload`) and React UI (`cd web && npm run dev`).
2. Show **Workspace Page**: `3` ingested corpus documents (`academic_regulations.docx`, `scholarship_fee_policy.pdf`, `lab_hostel_conduct_policy.docx`), hierarchical clause counts, tables, and cross-reference graph.
3. Switch to **KB Explorer**: inspect Cytoscape ontology + rule dependency graph and extracted clauses with clickable provenance (`doc_id`, `page`, `clause_id`).

## Minute 1–3: Ask QA, Proof Trees, Defeasible Exceptions & Why-Not
Execute in the **Ask Page** (or via `.venv\Scripts\python demo/verify_demo.py`):
1. **Simple Lookup (`lookup`):**
   *"What is the fee for inspecting an evaluated End-Semester Examination answer script?"*
   -> Returns `INR 300`, citing `academic_regulations` **Clause `7.1`**.
2. **Defeasible Exception Override (`what_if`):**
   *"What if my attendance is 68% and I obtain Dean-approved Medical Leave — will I be allowed to take the End-Semester Exam?"*
   -> Returns `yes` (Clause `4.3` medical exception defeats Clause `4.2` bar).
3. **Strict Floor Defeating Exception (`yes_no_eligibility`):**
   *"Am I eligible to appear in the End-Semester Exam with 58% actual attendance and approved Medical Leave?"*
   -> Returns `no` (Clause `4.5` `< 60%` strict floor overrides Clause `4.3`).
4. **Why-Not Failure Diagnostic (`why_not`):**
   *"Why can I not register for 28 credits with a CGPA of 8.20?"*
   -> Returns `no`, pinpointing failing premise `8.20 < 8.50` in **Clause `2.3`**.
5. **CSP Numeric Requirement (`requirement`):**
   *"What minimum attendance percentage do I need to pass End-Semester Exam eligibility?"*
   -> Returns tight lower bound `attendance >= 75` (default Cl. `4.1`) / `65` (with medical Cl. `4.3`).

## Minute 3–4.5: Multi-Hop, Counterfactuals, Typos & Contradiction Traps
6. **Typo Robustness (`typo_robustness`):**
   *"Can I entr the High-Rsk Lab alne if I have Safty Certificaton?"*
   -> Damerau-Levenshtein corrects `entr`/`rsk`/`alne`/`safty certificaton` and returns `no` citing **Clause `2.3`** (solo entry prohibited).
7. **Out-of-Scope Abstention (`unanswerable`):**
   *"Which bank account number should tuition fees be wired to?"*
   -> Clean fail-safe abstention: `"Not found in the document."`
8. **Consistency Center:**
   Open **Consistency Page** to inspect detected contradiction traps (e.g., `academic_regulations` Clause `6.4` Capstone Restriction vs. Clause `6.5` Final-Year Exception) with equal-priority conflict warnings.

## Minute 4.5–6: Rule Studio & Evaluation Dashboard
9. Open **Rule Studio**: edit a Rule DSL block live, test dry-run against custom facts, and verify line-accurate error handling.
10. Open **Evaluation Dashboard**: inspect live metrics (**96.83%** gold accuracy across 126 questions, **100.0%** abstention recall, **-67.46%** ablation drop when inference is disabled, `0.58 ms` latency at `100k` rules), confirming `LLM: OFF (not part of reasoning)`.
