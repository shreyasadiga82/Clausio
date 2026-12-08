# Clausio Live Demo Script (6 Minutes)

This script demonstrates the single-command, zero-NLP, zero-LLM Clausio engine end-to-end. Run `.venv\Scripts\python demo/verify_demo.py` beforehand to pre-check all deterministic answers.

## Minute 0–1: Single-Command Demo Boot & Workspace
1. Launch with one command (`.\start.ps1` on Windows or `./start.sh` on macOS/Linux) — boots API + production React UI on a single port (`http://127.0.0.1:8000`) with **Demo Mode active** (no login wall) and the 3 sample policy documents preloaded.
2. Show **Home / Workspace**: `3` ingested corpus documents (`academic_regulations.docx`, `scholarship_fee_policy.pdf`, `lab_hostel_conduct_policy.docx`), clause tree, extracted tables, and `LLM: OFF` pill.
3. Show **KB Explorer**: inspect interactive Cytoscape rule dependency graph and document-driven ontology concepts.

## Minute 1–3: Ask QA, Span Highlighting, Multi-Turn Follow-Ups & Proof Diagnostics
Execute in **Ask & Verify**:
1. **Simple Lookup + Exact Span Highlight (`lookup`):**
   *"What is the fee for inspecting an evaluated End-Semester Examination answer script?"*
   -> Returns `INR 300`, citing `academic_regulations` **Clause `7.1`**. Click the citation pill to open the Source Viewer — the exact matched sentence highlights and smoothly scrolls into view.
2. **Defeasible Exception + Multi-Turn Follow-Up:**
   Turn 1: *"Am I eligible for the End-Semester Exam with 70% attendance?"* -> `Not Eligible / No` (**Clause `4.2`**).
   Turn 2: *"and if my attendance were 80?"* -> inherits `exam_eligible` goal & updates session fact -> `Eligible / Yes` (**Clause `4.1`**).
3. **Interactive Proof Tree -> `"Why not this rule?"`:**
   Ask *"What if my attendance is 68% and I obtain Dean-approved Medical Leave — will I be allowed to take the End-Semester Exam?"* -> Returns `yes` (Clause `4.3` medical exception defeats `4.2`). Open the **Proof Tree** tab, click any rule node, and click **"Why not this rule?"** to inspect the rule DSL, priority, defeat status, and competing sibling rules.
4. **Why-Not Failure Diagnostic & Strict Floor:**
   *"Why can I not register for 28 credits with a CGPA of 8.20?"* -> pinpoints failing premise `8.20 < 8.50` (**Clause `2.3`**).

## Minute 3–4.5: Cross-Doc Comparison, Typos, Abstention & Teach Clausio
5. **Cross-Document Comparison (`comparison`):**
   *"Which policy has the higher penalty?"* -> compares peak penalties across all loaded policy documents (`lab_hostel_conduct_policy` INR 10,000 vs `scholarship_fee_policy` / `academic_regulations`), citing every matched document and clause.
6. **Typo Robustness & Out-of-Scope Abstention:**
   - *"Can I entr the High-Rsk Lab alne if I have Safty Certificaton?"* -> `no` (**Clause `2.3`**).
   - *"Which bank account number should tuition fees be wired to?"* -> `"Not found in the document."`
7. **Teach Clausio (Live Rule DSL Authoring + Diff):**
   Ask *"Am I eligible for the End-Semester Exam with 59% attendance?"* -> `Not Eligible / No`. Click **Teach Clausio**, author a custom higher-priority exception rule in Rule DSL, click **Apply Rule & Re-Ask**, and inspect the live **Before vs After** verdict diff.

## Minute 4.5–6: Unseen Upload Generalisation & Honest Evaluation Dashboard
8. **Upload Unseen Policy Document:** Drop a new `.docx` / `.pdf` / `.txt` in **Upload** -> the Universal Clause Compiler + Concept Induction extract structured rules, range tables, and askable predicates automatically with zero per-document patterns.
9. **Evaluation Dashboard:** Inspect strict Evaluation v2 results (`LLM: OFF`):
   - **Dev (`126`):** `94.44%` accuracy (`95% CI [90.5%, 98.4%]`), `0.837` Clause F1, `100.0%` abstention recall, `0.79%` wrong-confident rate.
   - **Held-Out (`64`, pure universal + induced):** `81.25%` accuracy (`95% CI [71.9%, 90.6%]`), `0.00%` wrong-confident rate.
   - **Paraphrase (`66`):** `89.39%` accuracy (`95% CI [81.8%, 95.5%]`), `0.00%` wrong-confident rate.
   - **Ablation (`No Inference`):** `-65.9%` drop on Dev (`94.4% -> 28.6%`), confirming symbolic inference drives accuracy.
