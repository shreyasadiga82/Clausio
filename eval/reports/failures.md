# Failure Analysis Report

- **Total Evaluated:** 126
- **Overall Accuracy:** 96.83%
- **Total Failures:** 4

## Root Cause: `false_abstention` (2)
- **acad_16** (`yes_no_eligibility`): Can I apply for formal re-evaluation of my Continuous Internal Assessment marks? -> false_abstention (abstain: Not found in the document.) | query=`?- component_reeval_eligible(X).`
- **cond_15** (`yes_no_eligibility`): Can a student appeal a first Minor Offence fine of INR 500 without biometric gate logs? -> false_abstention (need_info: I need the following information: biometric_absence_proof(me), offence_level(me, minor)) | query=`?- appeal_admissible(me, yes).`

## Root Cause: `wrong_clause_cited` (2)
- **schol_26** (`why_not`): Why am I not receiving the Tier 1 INR 60,000 scholarship even though I have CGPA 9.10 and zero backlogs? -> wrong_clause_cited (got ['3.1'], expected ['3.4', '3.5']) | query=`WHY_NOT ?- scholarship_eligible(me, X, X1) WITH cgpa(me, 9.1[cgpa]), active_backlogs(me, 0).`
- **cond_17** (`what_if`): What if a student with a Minor Offence fine of INR 500 submits timestamped biometric gate logs showing they were off-campus? -> wrong_clause_cited (got ['4.1'], expected ['6.3']) | query=`WHAT_IF ?- offence_fine(me, X) WITH offence_level(me, minor), biometric_absence_proof(me).`
