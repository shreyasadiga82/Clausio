# Phase 14 Report: Submission & Viva Kit

## Summary

Phase 14 finalized all AID201A assignment submission artifacts: two-column IEEE academic report deliverables (`report/Clausio_IEEE_Report.docx` and `report/Clausio_IEEE_Report.pdf`), a 300-dpi system architecture diagram, synchronized documentation matching verified Phase 12/13 metrics, a 40-question Viva preparation guide, an expanded 10-check automated demo verifier plus 1-page printable demo cheat sheet, clean submission archive (`Clausio_submission.zip`), and clean extract-and-boot verification.

---

## Deliverables Implemented

1. **IEEE Report Generator & Submission Report ([build_ieee_report.py](../report_pack/build_ieee_report.py), [Clausio_IEEE_Report.pdf](../../report/Clausio_IEEE_Report.pdf), [Clausio_IEEE_Report.docx](../../report/Clausio_IEEE_Report.docx)):**
   - Authored in authentic two-column IEEE format aligned with `AID201A` (`3 + 7 + 5 = 15 Marks` rubric and Course Outcomes CO-1 through CO-5), strictly bounded within the 6-page assignment ceiling (`3` balanced two-column pages verified via `pypdfium2` page renders).
   - Embeds five `>= 300 dpi` figures ([architecture_diagram.png](../report_pack/architecture_diagram.png), [split_comparison.png](../report_pack/split_comparison.png), [ablation_bars.png](../report_pack/ablation_bars.png), [accuracy_by_category.png](../report_pack/accuracy_by_category.png), [latency_vs_kb_size.png](../report_pack/latency_vs_kb_size.png)), four quantitative tables matching [results.json](../../eval/reports/results.json) and [perf.md](../../eval/reports/perf.md), `12` IEEE references, worked defeasible rule chains, and printed-submission examiners checklist.

2. **Viva Preparation Guide ([docs/VIVA.md](../VIVA.md)):**
   - 40 technical and evaluation Q&As (strictly `<= 3` lines per answer) spanning symbolic KR, Universal Clause Compilation, Concept Induction, Tabled SLD resolution, stratified NAF, Nute defeasible priorities, abduction, interval CSP bounds, strict multi-split evaluation, `(A)-(H)` ablations, failure analysis, and Course Outcome mapping.

3. **Demo Kit & Verification ([demo/cheat_sheet.md](../../demo/cheat_sheet.md), [demo/verify_demo.py](../../demo/verify_demo.py)):**
   - Added 1-page printable demo cheat sheet with exact 3-command launch and 6-minute live walkthrough cues.
   - Expanded `demo/verify_demo.py` to 10 end-to-end automated checks (`1..7` core queries, `#8` cross-doc comparison, `#9` multi-turn follow-up inheritance, `#10` live `Teach Clausio` rule diff).

4. **Documentation Consistency ([JUSTIFICATION.md](../JUSTIFICATION.md), [LIMITATIONS.md](../LIMITATIONS.md), [README.md](../../README.md)):**
   - Synced CO mapping and limitation notes with verified Phase 12/13 numbers (`Dev 94.44%`, `Held-Out 81.25%`, `Paraphrase 89.39%`, `100k` rules query `0.383 ms`, `3-doc p95 = 239.80 ms`) using strictly relative links.

5. **Clean Release & Fresh-Clone Extract Verification:**
   - Built `Clausio_submission.zip` excluding `.git`, `.venv`, `node_modules`, caches, `.env`, and runtime SQLite DBs; verified clean extraction into an isolated temp directory and single-port Demo Mode boot (`GET /health` returning `demo_mode=true`, `documents=3`, `llm_enabled=false`).

---

## Final Verification Gate

- `ruff check src eval tests` & `mypy src` & `tsc -b` & `vite build`
- `.venv\Scripts\python demo/verify_demo.py` (10/10 checks green)
- `.venv\Scripts\pytest tests -q` (full suite + Playwright UI + smoke suite)
- Git commit `phase 14: submission and viva kit` & tag `v1.0-submission`
