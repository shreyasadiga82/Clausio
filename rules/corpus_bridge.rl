# Curated compositional rules bridging multi-clause corpus provisions

rule R_COURSE_PASS priority=6 source="3.3" doc="academic_regulations" page=1:
  IF cia_marks(S, C) AND C >= 16 AND ese_marks(S, E) AND E >= 21 AND Total is C + E AND Total >= 40
  THEN course_passed(S, yes)

rule R_COURSE_FAIL_CIA priority=7 source="3.3(a)" doc="academic_regulations" page=1:
  IF cia_marks(S, C) AND C < 16
  THEN course_passed(S, no)

rule R_COURSE_FAIL_ESE priority=7 source="3.3(b)" doc="academic_regulations" page=1:
  IF ese_marks(S, E) AND E < 21
  THEN course_passed(S, no)

rule R_EXAM_DEFAULT_OK priority=2 source="4.1" doc="academic_regulations" page=2:
  IF student(S) AND attendance(S, A) AND A >= 75
  THEN exam_eligible(S, yes)

rule R_SCHOL_GRACE_TIER1 priority=7 source="5.4" doc="scholarship_fee_policy" page=3:
  IF cgpa(S, C) AND C between 8.25 and 8.49 AND hospitalization_days(S, H) AND H > 14
  THEN renew_tier_1(S, probation_50pct)
