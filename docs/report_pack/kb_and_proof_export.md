# Sample Knowledge Base & Defeasible Proof Export

## 1. Domain Ontology Snippet (`ontology/academic.yaml`)
```mermaid
flowchart TD
    STU["student (entity)"] --> UG["ug_student (is-a student)"]
    STU --> PG["pg_student (is-a student)"]
    STU --> FY["final_year_student (is-a student)"]
    ATT["attendance (%)"] --> EXAM["exam_eligible (enum: yes/no)"]
    MED["medical_leave_approved (boolean)"] --> EXAM
    INST["institute_representation_approved (boolean)"] --> EXAM
```

## 2. Sample Defeasible Rule Chain (`rules/` & Extracted KB)
```prolog
rule R_EXAM_DEFAULT_OK priority=2 source="4.1" doc="academic_regulations" page=2:
  IF student(S) AND attendance(S, A) AND A >= 75
  THEN exam_eligible(S, yes)

rule R_academic_regulations_4_2_15 priority=8 source="4.2" doc="academic_regulations" page=2:
  IF student(S) AND attendance(S, A) AND A < 75
  THEN exam_eligible(S, no)

rule R_academic_regulations_4_3_16 priority=9 exception_of=R_academic_regulations_4_2_15 source="4.3" doc="academic_regulations" page=2:
  IF student(S) AND attendance(S, A) AND A >= 65 AND A < 75 AND medical_leave_approved(S)
  THEN exam_eligible(S, yes)

rule R_ATTEND_FLOOR_STRICT priority=12 source="4.5" doc="academic_regulations" page=2:
  IF attendance(S, A) AND A < 60
  THEN exam_eligible(S, no)
```

## 3. Verified Proof Trace Export
**Question:** *"What if my attendance is 68% and I obtain Dean-approved Medical Leave — will I be allowed to take the End-Semester Exam?"* (`acad_17`)
- **Compiled Query:** `WHAT_IF ?- exam_eligible(me, Outcome) WITH attendance(me, 68[%]), medical_leave_approved(me).`
- **Verdict:** `yes` | **Citations:** `[academic_regulations Clause 4.3, p.2]`
- **Defeasible Trace:**
  1. Candidate `R_academic_regulations_4_2_15` (`priority=8`, Cl. `4.2`) derives `exam_eligible(me, no)` because `68 < 75`.
  2. Exception `R_academic_regulations_4_3_16` (`priority=9`, `exception_of=R_academic_regulations_4_2_15`, Cl. `4.3`) derives `exam_eligible(me, yes)` because `65 <= 68 < 75` and `medical_leave_approved(me)`.
  3. Defeasible resolver **defeats** Clause `4.2` rule in favor of higher-priority exception Clause `4.3`.
- **Contrastive Check (`acad_14`):** At `58%` attendance with approved Medical Leave, `R_ATTEND_FLOOR_STRICT` (`priority=12`, Cl. `4.5`: `58 < 60`) defeats lower-priority rules and concludes `exam_eligible(me, no)` (`verdict: no`, citing Clause `4.5`).
