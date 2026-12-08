# Strict Failure Analysis Report (v2)

## Split: `dev` (126 questions)
- Accuracy: **94.44%** (95% CI [90.5%, 98.4%])
- Clause F1: **0.837** | Wrong-Confident Rate: **0.79%** (1/126)
### Wrong-Confident (High Band) Bugs in `dev` (1)
- **schol_24** (`why_not`): Why am I not eligible for Tier 2 scholarship if my CGPA is 8.00 and my family income is INR 6,50,000? -> `missing_expected_facts (['650000'])` | got `Not satisfied: Rule R_scholarship_fee_policy_3_2_5 (clause 3.2) failed at premise #3: active_backlogs(me, 0).`
### Root Cause: `missing_expected_facts` (4)
- **acad_41** (`typo_robustness`, conf=Medium): What is the re-evaluaton fee per corse and when is it refnded? -> missing_expected_facts (['100|refund|5']) | got=`1200 INR, 10`
- **schol_24** (`why_not`, conf=High): Why am I not eligible for Tier 2 scholarship if my CGPA is 8.00 and my family income is INR 6,50,000? -> missing_expected_facts (['650000']) | got=`Not satisfied: Rule R_scholarship_fee_policy_3_2_5 (clause 3.2) failed at premise #3: active_backlogs(me, 0).`
- **cond_22** (`why`, conf=Medium): Why was a student fined INR 2,500 on their second Minor Offence? -> missing_expected_facts (['major', '2500']) | got=`Derived because: 500.`
- **cond_31** (`comparison`, conf=Medium): Compare the weekday closing times of General Computing Labs versus High-Risk Wet/Hardware Labs. -> missing_expected_facts (['18:30']) | got=`Comparison result: general, "weekday 09:00 to 22:00 / weekend 09:00 to 18:00 hours"; 2.`
### Root Cause: `numeric_mismatch` (2)
- **schol_28** (`requirement`, conf=Medium): What minimum CGPA do I need under the Grace Semester Provision to retain a Tier 2 scholarship at 50% disbursement? -> numeric_mismatch (got [7.0, 600000.0], expected [6.75]) | got=`Required condition: 7; 600000.`
- **cond_12** (`multi_hop`, conf=Medium): A student has a guest in the hostel common room at 20:30 hours. What offence level and fine apply? -> numeric_mismatch (got [2500.0], expected [2500.0, 14.0]) | got=`2500`
### Root Cause: `spurious_conflict` (1)
- **acad_42** (`typo_robustness`, conf=Low): Can a final-year studnt with 1 active backlg and CGPA 7.80 regster for Capstone? -> spurious_conflict (got conflict, expected text) | got=`Conflicting clauses apply (no; yes); see contradictions and proof details.`

## Split: `heldout` (64 questions)
- Accuracy: **81.25%** (95% CI [71.9%, 90.6%])
- Clause F1: **0.792** | Wrong-Confident Rate: **0.00%** (0/64)
### Root Cause: `false_abstention` (6)
- **lib_06** (`yes_no_eligibility`, conf=Low): Can a borrower with INR 650 in unpaid fines reserve library equipment? -> false_abstention (need_info: I need the following information: borrow(me, X)) | got=`I need the following information: borrow(me, X)`
- **lib_07** (`yes_no_eligibility`, conf=Low): May hazardous reagents be removed from storage rooms? -> false_abstention (abstain: Not found in the document.) | got=`Not found in the document.`
- **lib_08** (`what_if`, conf=Low): What if a maintenance technician calibrates high-voltage equipment without active safety lockouts? -> false_abstention (need_info: I need the following information: maintenance_technicians_calibrate_equipment(me)) | got=`I need the following information: maintenance_technicians_calibrate_equipment(me)`
- **lib_11** (`why`, conf=Low): Why are borrowers with INR 600 unpaid fines barred from reserving equipment? -> false_abstention (need_info: I need the following information: borrow(me, X)) | got=`I need the following information: borrow(me, X)`
- **aid_05** (`lookup`, conf=Low): What ink colors must the First Examiner and Second Examiner use for comments? -> false_abstention (abstain: Not found in the document.) | got=`Not found in the document.`
- **aid_06** (`numeric`, conf=Low): What examiner mark variation threshold triggers consultation with the Chairman BoE? -> false_abstention (abstain: Not found in the document.) | got=`Not found in the document.`
### Root Cause: `numeric_mismatch` (1)
- **aid_15** (`aggregation`, conf=Medium): How many Course Outcomes (COs) are listed in the assignment specification? -> numeric_mismatch (got [], expected [5.0]) | got=`Course Outcomes (COs)`
### Root Cause: `wrong_clause_cited` (5)
- **aid_04** (`lookup`, conf=Medium): To whom must the printed assignment be submitted? -> wrong_clause_cited (got ['p_10'], expected ['p_12']) | got=`The assignment has to be neatly word processed as per the prescribed format.`
- **aid_09** (`what_if`, conf=Medium): What if the variation between First and Second Examiner marks is 2 marks? -> wrong_clause_cited (got ['p_9'], expected ['p_5']) | got=`Maximum 15`
- **aid_10** (`what_if`, conf=Medium): What if the variation between First and Second Examiner marks is 5 marks? -> wrong_clause_cited (got ['p_9'], expected ['p_5']) | got=`Maximum 15`
- **aid_13** (`requirement`, conf=Medium): What must students submit for Assignment 1? -> wrong_clause_cited (got ['p_10'], expected ['p_23', 'p_24', 'p_25']) | got=`The assignment has to be neatly word processed as per the prescribed format.`
- **aid_14** (`aggregation`, conf=Medium): How many questions are in Assignment 1? -> wrong_clause_cited (got ['p_4'], expected ['p_8']) | got=`The marks for all the questions of the assignment have to be written only in the Component – CET A: Assignment table.`

## Split: `paraphrase` (66 questions)
- Accuracy: **89.39%** (95% CI [81.8%, 95.5%])
- Clause F1: **0.788** | Wrong-Confident Rate: **0.00%** (0/66)
### Root Cause: `missing_expected_facts` (2)
- **para_cond_11** (`multi_hop`, conf=Medium): Eight months after a prior Major Offence, a student commits a second Major Offence. What penalty applies? -> missing_expected_facts (['severe']) | got=`10000 INR`
- **para_schol_07** (`numeric`, conf=Medium): If withdrawal occurs 10 days prior to the Semester Start Date, what refund percentage and deduction apply? -> missing_expected_facts (['1000']) | got=`90; 1; 14; 0; 30; 100; 15; 50; 16; 80`
### Root Cause: `numeric_mismatch` (2)
- **para_cond_10** (`multi_hop`, conf=Medium): If a student had a Minor Offence 6 months earlier and commits a second Minor Offence now, what fine applies? -> numeric_mismatch (got [500.0], expected [2500.0]) | got=`500; minor`
- **para_cond_12** (`multi_hop`, conf=Medium): With an external guest in the hostel common room at 20:30 hours, what fine and offence tier apply? -> numeric_mismatch (got [9.0, 0.0, 20.0, 0.0], expected [2500.0, 14.0]) | got=`"09:00 to 20:00 hours"`
### Root Cause: `wrong_clause_cited` (3)
- **para_acad_07** (`numeric`, conf=Medium): When course registration happens on working day 8, what late fee applies? -> wrong_clause_cited (got ['4.2'], expected ['2.4']) | got=`1000; 1; 15`
- **para_cond_22** (`why`, conf=Medium): Why does a second Minor Offence carry an INR 2,500 penalty? -> wrong_clause_cited (got ['4.3', '4.4'], expected ['4.1', '4.2']) | got=`Derived because: 3; 5500; 20.`
- **para_schol_03** (`lookup`, conf=Medium): Are hostel and mess bills paid by tuition fee waivers? -> wrong_clause_cited (got ['3.3'], expected ['2.2']) | got=`100; 40`
