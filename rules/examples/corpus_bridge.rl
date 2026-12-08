# Curated compositional rules bridging multi-clause corpus provisions

rule R_COURSE_PASS priority=6 source="3.3" doc="academic_regulations" page=1:
  IF cia_marks(S, C) AND C >= 16 AND ese_marks(S, E) AND E >= 21 AND Total is C + E AND Total >= 40
  THEN course_passed(S, yes)

rule R_COURSE_FAIL_CIA priority=7 source="3.3" doc="academic_regulations" page=1:
  IF cia_marks(S, C) AND C < 16
  THEN course_passed(S, no)

rule R_COURSE_FAIL_ESE priority=7 source="3.3" doc="academic_regulations" page=1:
  IF ese_marks(S, E) AND E < 21
  THEN course_passed(S, no)

rule R_EXAM_DEFAULT_OK priority=2 source="4.1" doc="academic_regulations" page=2:
  IF student(S) AND attendance(S, A) AND A >= 75
  THEN exam_eligible(S, yes)

rule R_SCHOL_GRACE_TIER1 priority=7 source="5.4" doc="scholarship_fee_policy" page=3:
  IF cgpa(S, C) AND C between 8.25 and 8.49 AND hospitalization_days(S, H) AND H > 14
  THEN renew_tier_1(S, probation_50pct)

rule R_SCHOL_GRACE_TIER2 priority=7 source="5.4" doc="scholarship_fee_policy" page=3:
  IF cgpa(S, C) AND C between 7.00 and 7.49 AND hospitalization_days(S, H) AND H > 14
  THEN renew_tier_2(S, probation_50pct)

rule R_INST_REP_EXC priority=9 exception_of=R_academic_regulations_4_2_15 source="4.4" doc="academic_regulations" page=2:
  IF student(S) AND attendance(S, A) AND A >= 60 AND institute_representation_approved(S)
  THEN exam_eligible(S, yes)

fact F_CIA_TOTAL source="3.1" doc="academic_regulations" page=1: cia_marks_max(40[marks]).
fact F_CIA_DETAIL source="3.2" doc="academic_regulations" page=1: cia_component_count(3, 40[marks]).
fact F_LAB_PASS source="3.4" doc="academic_regulations" page=1: lab_marks(passing_threshold, 50[marks]).

rule R_ATTEND_FLOOR_STRICT priority=12 source="4.5" doc="academic_regulations" page=2:
  IF attendance(S, A) AND A < 60
  THEN exam_eligible(S, no)

rule R_DETAINED_DX priority=8 source="4.2" doc="academic_regulations" page=2:
  IF attendance(S, A) AND A < 75 AND NOT medical_leave_approved(S) AND NOT institute_representation_approved(S)
  THEN detained_dx(S)

rule R_SUPP_ELIG_OK priority=5 source="6.2" doc="academic_regulations" page=3:
  IF student(S) AND cia_marks(S, C) AND C >= 16 AND NOT detained_dx(S)
  THEN supplementary_eligible(S, yes)

rule R_SUPP_DETAINED_DX priority=9 exception_of=R_SUPP_ELIG_OK source="6.3" doc="academic_regulations" page=3:
  IF detained_dx(S)
  THEN supplementary_eligible(S, no)

rule R_SUPP_NO_ATTEND priority=9 exception_of=R_SUPP_ELIG_OK source="6.3" doc="academic_regulations" page=3:
  IF attendance(S, A) AND A < 75 AND NOT medical_leave_approved(S) AND NOT institute_representation_approved(S)
  THEN supplementary_eligible(S, no)

rule R_SUPP_ELIG_LOW_CIA priority=7 source="6.2" doc="academic_regulations" page=3:
  IF student(S) AND cia_marks(S, C) AND C < 16
  THEN supplementary_eligible(S, no)

rule R_REGULAR_CREDITS priority=5 source="2.2" doc="academic_regulations" page=1:
  IF student(S) AND cgpa(S, C) AND C >= 5.0 AND C < 8.5
  THEN max_credits(S, 24)

rule R_PROBATION_CAP_ACTIVE priority=9 source="5.3" doc="academic_regulations" page=2:
  IF student(S) AND cgpa(S, C) AND C < 5.0
  THEN max_credits(S, 18)

rule R_PROBATION_CAP_LIFTED priority=6 source="5.3" doc="academic_regulations" page=2:
  IF student(S) AND cgpa(S, C) AND C >= 5.5 AND C < 8.5
  THEN max_credits(S, 24)

rule R_HIGH_CGPA_CREDITS priority=8 source="2.3" doc="academic_regulations" page=1:
  IF student(S) AND cgpa(S, C) AND C >= 8.5
  THEN max_credits(S, 28)

rule R_REEVAL_REFUND_FULL priority=6 source="7.3" doc="academic_regulations" page=3:
  IF student(S) AND score_increase(S, D) AND D >= 5
  THEN reevaluation_refund(S, 1200)

fact F_FULL_TUITION source="1.2.2" doc="scholarship_fee_policy" page=1: full_tuition_fee(200000[INR]).
fact F_HOSTEL_EXCLUDED source="2.2" doc="scholarship_fee_policy" page=1: waiver_covers_hostel(no).
fact F_PWD_MIN source="3.3" doc="scholarship_fee_policy" page=2: pwd_min_disability(40%).
fact F_SCHOL_UNPAID_CANCEL source="4.4" doc="scholarship_fee_policy" page=2: registration_cancelled(beyond_30_days).

rule R_NET_SLAB_A priority=5 source="2.1" doc="scholarship_fee_policy" page=1:
  IF family_income(S, I) AND I <= 100000
  THEN net_tuition_fee(S, 0)

rule R_NET_SLAB_B priority=5 source="2.1" doc="scholarship_fee_policy" page=1:
  IF family_income(S, I) AND I between 100001 and 500000
  THEN net_tuition_fee(S, 68000)

rule R_NET_SLAB_C priority=5 source="2.1" doc="scholarship_fee_policy" page=1:
  IF family_income(S, I) AND I between 500001 and 800000
  THEN net_tuition_fee(S, 134000)

rule R_NET_SLAB_D priority=5 source="2.1" doc="scholarship_fee_policy" page=1:
  IF family_income(S, I) AND I > 800000
  THEN net_tuition_fee(S, 200000)

rule R_NET_PWD_OVERRIDE priority=10 source="3.3" doc="scholarship_fee_policy" page=2:
  IF disability_pct(S, D) AND D >= 40
  THEN net_tuition_fee(S, 0)

rule R_LATE_FEE_CALC priority=7 source="4.3" doc="scholarship_fee_policy" page=2:
  IF days_late(S, D) AND D between 16 and 30 AND Extra is D - 15 AND Fee is 2500 + Extra * 100
  THEN late_fee(S, Fee)

rule R_SCHOL_APPEAL_RESTORE priority=8 source="5.2" doc="scholarship_fee_policy" page=3:
  IF appeal_overturned(S)
  THEN scholarship_restored(S, yes)

rule R_SCHOL_REAPPLY_5_5 priority=8 source="5.5" doc="scholarship_fee_policy" page=3:
  IF active_backlogs(S, 0) AND cgpa(S, C) AND C >= 7.5
  THEN reapply_eligible(S, tier_2_if_income_eligible)

rule R_REFUND_100 priority=5 source="4.5" doc="scholarship_fee_policy" page=2:
  IF withdrawal_days_before(S, D) AND D >= 15
  THEN refund_pct(S, 100)

rule R_REFUND_90 priority=6 source="4.5" doc="scholarship_fee_policy" page=2:
  IF withdrawal_days_before(S, D) AND D between 1 and 14
  THEN refund_pct(S, 90)

rule R_REFUND_80 priority=5 source="4.5" doc="scholarship_fee_policy" page=2:
  IF withdrawal_days_after(S, D) AND D between 1 and 15
  THEN refund_pct(S, 80)

rule R_REFUND_50 priority=5 source="4.5" doc="scholarship_fee_policy" page=2:
  IF withdrawal_days_after(S, D) AND D between 16 and 30
  THEN refund_pct(S, 50)

rule R_REFUND_AMT_80 priority=7 source="4.5" doc="scholarship_fee_policy" page=2:
  IF full_tuition_fee(Full) AND withdrawal_days_after(S, D) AND D between 1 and 15 AND Net is Full * 80 / 100 - 2000
  THEN refund_amount(S, Net)

rule R_REFUND_0 priority=5 source="4.5" doc="scholarship_fee_policy" page=2:
  IF withdrawal_days_after(S, D) AND D > 30
  THEN refund_pct(S, 0)

rule R_SCHOL_NO_STACK_WAIVER priority=9 exception_of=R_scholarship_fee_policy_3_1_4 source="3.4" doc="scholarship_fee_policy" page=2:
  IF tuition_waiver(S, W) AND W >= 100 AND NOT department_topper(S)
  THEN scholarship_eligible(S, no_stacking_denied, 0[INR])

rule R_SCHOL_NO_STACK_INCOME priority=9 exception_of=R_scholarship_fee_policy_3_1_4 source="3.4" doc="scholarship_fee_policy" page=2:
  IF family_income(S, I) AND I <= 100000 AND NOT department_topper(S)
  THEN scholarship_eligible(S, no_stacking_denied, 0[INR])

rule R_SCHOL_TOPPER_WAIVER_EXC priority=11 exception_of=R_SCHOL_NO_STACK_WAIVER source="3.5" doc="scholarship_fee_policy" page=2:
  IF department_topper(S) AND cgpa(S, C) AND C >= 9.5
  THEN scholarship_eligible(S, tier_1, 60000[INR])

rule R_SCHOL_TOPPER_INCOME_EXC priority=11 exception_of=R_SCHOL_NO_STACK_INCOME source="3.5" doc="scholarship_fee_policy" page=2:
  IF department_topper(S) AND cgpa(S, C) AND C >= 9.5
  THEN scholarship_eligible(S, tier_1, 60000[INR])

fact F_GEN_LAB_HOURS source="2.1" doc="lab_hostel_conduct_policy" page=1: computing_lab_close_time(general, "weekday 09:00 to 22:00 / weekend 09:00 to 18:00 hours").
fact F_CURFEW_HOURS source="3.1" doc="lab_hostel_conduct_policy" page=2: curfew_start_time("23:00 hours to 05:30 hours daily").
fact F_QUIET_HOURS source="3.2" doc="lab_hostel_conduct_policy" page=2: quiet_hours("22:30 to 06:30 hours").
fact F_GUEST_HOURS source="3.3" doc="lab_hostel_conduct_policy" page=2: guest_hours("09:00 to 20:00 hours").
fact F_SHOW_CAUSE source="6.1" doc="lab_hostel_conduct_policy" page=3: show_cause_days(3[days]).
fact F_APPEAL_DECISION source="6.4" doc="lab_hostel_conduct_policy" page=3: appeal_decision_days(15[days]).

rule R_LATE_ENTRY_FREE priority=8 source="3.4" doc="lab_hostel_conduct_policy" page=2:
  IF signed_permit(S)
  THEN late_entry_penalty(S, 0)

rule R_EMERGENCY_OK priority=10 source="5.1" doc="lab_hostel_conduct_policy" page=3:
  IF student(S) AND emergency_situation(S)
  THEN emergency_override(S, yes)

rule R_HR_LAB_DAY_OK priority=6 source="2.2" doc="lab_hostel_conduct_policy" page=1:
  IF lab_safety_certified(S) AND NOT solo_entry(S) AND NOT weekend_day(S)
  THEN high_risk_lab_allowed(S, yes)

rule R_HR_LAB_WEEKEND_NO priority=9 source="2.2" doc="lab_hostel_conduct_policy" page=1:
  IF weekend_day(S)
  THEN high_risk_lab_allowed(S, no)

rule R_HR_LAB_SOLO_NO priority=9 source="2.3" doc="lab_hostel_conduct_policy" page=1:
  IF solo_entry(S)
  THEN high_risk_lab_allowed(S, no)

rule R_GEN_LAB_LATE_NO priority=6 source="2.1" doc="lab_hostel_conduct_policy" page=1:
  IF ug_student(S) AND late_night_hours(S)
  THEN general_lab_allowed(S, no)

rule R_GEN_LAB_CAPSTONE_OK priority=9 exception_of=R_GEN_LAB_LATE_NO source="2.4" doc="lab_hostel_conduct_policy" page=1:
  IF final_year_student(S) AND late_night_hours(S)
  THEN general_lab_allowed(S, yes)

fact F_OFFENCE_TIERS source="4.1" doc="lab_hostel_conduct_policy" page=2: offence_tier_count(3).

rule R_SECOND_MINOR_NO_ESC priority=7 source="4.2" doc="lab_hostel_conduct_policy" page=2:
  IF offence_level(S, minor) AND months_since_prior(S, M) AND M > 12
  THEN offence_fine(S, 500[INR])

rule R_SECOND_MINOR_ESC priority=9 exception_of=R_lab_hostel_conduct_policy_table_1_r0_15 source="4.2" doc="lab_hostel_conduct_policy" page=2:
  IF minor_offences_in_year(S, N) AND N == 2 AND months_since_prior(S, M) AND M <= 12
  THEN offence_fine(S, 2500[INR])

rule R_SECOND_MINOR_LVL priority=9 source="4.2" doc="lab_hostel_conduct_policy" page=2:
  IF minor_offences_in_year(S, N) AND N == 2 AND months_since_prior(S, M) AND M <= 12
  THEN offence_level(S, major)

rule R_THREE_MINOR_SEVERE priority=10 exception_of=R_lab_hostel_conduct_policy_table_1_r0_15 source="4.3" doc="lab_hostel_conduct_policy" page=2:
  IF minor_offences_in_year(S, N) AND N >= 3
  THEN offence_fine(S, 10000[INR])

rule R_THREE_MINOR_LVL priority=10 source="4.3" doc="lab_hostel_conduct_policy" page=2:
  IF minor_offences_in_year(S, N) AND N >= 3
  THEN offence_level(S, severe)

rule R_SECOND_MAJOR_ESC priority=10 exception_of=R_lab_hostel_conduct_policy_table_1_r1_16 source="4.3" doc="lab_hostel_conduct_policy" page=2:
  IF repeat_major_offence(S) AND months_since_prior(S, M) AND M <= 12
  THEN offence_fine(S, 10000[INR])

rule R_SECOND_MAJOR_LVL priority=10 source="4.3" doc="lab_hostel_conduct_policy" page=2:
  IF repeat_major_offence(S) AND months_since_prior(S, M) AND M <= 12
  THEN offence_level(S, severe)

rule R_THREE_MINOR_TOTAL priority=7 source="4.4" doc="lab_hostel_conduct_policy" page=2:
  IF minor_offences_in_year(S, N) AND N >= 3
  THEN total_repeat_minor_penalty(S, 5500[INR], 20[hours])

rule R_APPEAL_MINOR_OK priority=8 exception_of=R_lab_hostel_conduct_policy_6_3_14 source="6.3" doc="lab_hostel_conduct_policy" page=3:
  IF offence_level(S, minor) AND biometric_absence_proof(S)
  THEN appeal_admissible(S, yes)

rule R_EXPULSION_STAYED priority=7 source="6.4" doc="lab_hostel_conduct_policy" page=3:
  IF appeal_pending(S) AND NOT active_safety_threat(S)
  THEN expulsion_stayed(S, yes)
