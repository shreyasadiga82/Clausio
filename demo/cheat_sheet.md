# Clausio 1-Page Demo Cheat Sheet (AID201A)

## 1. Boot in 3 Commands (Offline · Demo Mode · Port 8000)
```powershell
python -m venv .venv ; .venv\Scripts\pip install -e ".[dev]"
cd web ; npm ci ; npm run build ; cd ..
.\start.ps1
```
*(macOS/Linux: `./start.sh` · Self-check: `clausio doctor` · Pre-check answers: `.venv\Scripts\python demo/verify_demo.py`)*

## 2. Six-Minute Demo Sequence
| Min | Page | Exact Action / Prompt | Expected Output & Proof |
| --- | --- | --- | --- |
| 0–1 | **Home / KB** | Show preloaded 3 docs (`academic_regulations`, `scholarship_fee_policy`, `lab_hostel_conduct_policy`), `LLM: OFF`, Cytoscape rule graph. | Zero login wall, `Demo Mode`, zero NLP/RAG/LLM. |
| 1–2 | **Ask (Span)** | *"What is the fee for inspecting an evaluated End-Semester Examination answer script?"* -> Click `Cl. 7.1` pill. | `300 INR, 7` (`Cl. 7.1`), drawer opens with exact sentence `<mark>` highlight. |
| 2–3 | **Ask (Follow-up & Proof)** | Turn 1: *"Am I eligible for the End-Semester Exam with 70% attendance?"*<br/>Turn 2: *"and if my attendance were 80?"*<br/>Turn 3: *"What if my attendance is 68% and I obtain Dean-approved Medical Leave — will I be allowed to take the End-Semester Exam?"* -> Open **Proof** tab -> click rule node -> **Why not this rule?** | Turn 1 `no` (`Cl. 4.2`); Turn 2 `yes` (`Cl. 4.1`, inherits goal & updates fact); Turn 3 `yes` (`Cl. 4.3` defeats `4.2`); Rule Diagnostic shows competing rules + DSL. |
| 3–4 | **Ask (Why-Not & Compare)** | *"Why can I not register for 28 credits with a CGPA of 8.20?"*<br/>*"Which policy has the higher penalty?"* | Fails premise #3 `8.2 < 8.5` (`Cl. 2.3`); Cross-doc comparison ranks `lab_hostel_conduct_policy` `INR 10,000` (`>=2` docs cited). |
| 4–5 | **Typos, Abstain & Teach** | *"Can I entr the High-Rsk Lab alne if I have Safty Certificaton?"*<br/>*"Which bank account number should tuition fees be wired to?"*<br/>On `59% attendance`, open **Teach Clausio**, paste `kind=strict priority=15` rule, click **Apply Rule & Re-Ask**. | `no` (`Cl. 2.3`, bounded Damerau-Levenshtein); `"Not found in the document."` (abstain); live Before `no` -> After `yes` diff. |
| 5–6 | **Upload & Eval** | Upload new `.docx`/`.txt` -> Universal Compiler & Concept Induction.<br/>Open **Evaluation** page. | **Dev:** `94.44%` \| **Held-Out:** `81.25%` \| **Para:** `89.39%` \| **No Inference Drop:** `-65.9%` \| **Wrong-Conf:** `0.79% / 0.00%`. |

## 3. Fast Emergency Recovery
- Verify demo offline before viva: `.venv\Scripts\python demo/verify_demo.py`
- Run smoke suite: `.venv\Scripts\pytest tests/e2e/test_smoke_demo.py -v`
- Reset clean DB if needed: delete `data/clausio.db*` and restart `.\start.ps1`
