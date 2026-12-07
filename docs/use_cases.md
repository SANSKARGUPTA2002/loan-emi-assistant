# Use cases (deliverable D1)

Generated from `scenarios/UC*.json` by `scripts/run_scenarios.py`.

## UC1 — One-shot quote from a single multi-detail message

* **Goal:** Get an EMI and an eligibility verdict without answering any follow-up question.
* **User input:** “I earn 80,000 a month and need a 6 lakh loan for 4 years”
* **Prior context:** None - brand-new conversation.
* **Expected system action:** NLU extracts income, amount and tenure from one sentence (memory: 3 slots filled). Tools: lookup_interest_rate -> calculate_emi -> check_eligibility.
* **Expected response:** A quote with rate 11.50%, EMI ₹15,653, total interest ₹1,51,344, EMI = 19.6% of income and the verdict ELIGIBLE with the rule IDs checked.
* **Success condition:** All three slots extracted from the one message; EMI equals the independently computed reference ₹15,653; verdict ELIGIBLE; the assistant asks no further question.
* **Actual result in this run:** PASS — stage=QUOTED; slots=monthly_income=80000, loan_amount=600000, tenure_months=48; EMI=₹15,653; rate=11.50%; eligible=True; successful writes=0

## UC2 — Guided multi-turn slot filling with a missing detail and an invalid value

* **Goal:** Be guided, one question at a time, to a quote when the user starts with only 'I need a loan'; an invalid amount must be rejected with the rule that was broken.
* **User input:** “I need a loan” (+ 4 more turns)
* **Prior context:** None - brand-new conversation; every later turn depends on the state saved by the earlier turns.
* **Expected system action:** State machine asks for the first missing slot each turn (memory: slots + 'awaiting'); validation against R-AMT-01 rejects ₹30,000; after the third detail the three tools run.
* **Expected response:** Questions for income, amount, tenure in that order; a rule-citing correction request for ₹30,000; then a quote with EMI ₹16,488 (ELIGIBLE).
* **Success condition:** Exactly the missing slot is asked for each turn; the invalid amount is NOT stored; state survives 5 turns; final EMI equals the reference ₹16,488.
* **Actual result in this run:** PASS — stage=QUOTED; slots=monthly_income=50000, loan_amount=500000, tenure_months=36; EMI=₹16,488; rate=11.50%; eligible=True; successful writes=0

## UC3 — User corrections: amount then tenure, with dependent values re-checked

* **Goal:** Change the loan amount and then the tenure after seeing a quote; everything that depends on the change must be recomputed and the verdict must follow.
* **User input:** “I earn 80,000 a month and need a 6 lakh loan for 4 years” (+ 2 more turns)
* **Prior context:** Turn 1 produces the UC1 quote (₹80,000/month, ₹6,00,000, 48 months). Turns 2-3 are follow-ups resolved against that state.
* **Expected system action:** 'make it 15 lakh instead' updates only loan_amount; the rate is reused (tenure unchanged) so only calculate_emi and check_eligibility run. 'what about 6 years?' updates only tenure; the rate is looked up again (new slab).
* **Expected response:** Turn 2: EMI ₹39,134 (48.9% of income) -> NOT ELIGIBLE (R-FOIR-01) with alternatives: up to ₹12,26,000 at 48 months, or 65 months for ₹15,00,000. Turn 3: rate 12.50%, EMI ₹29,717 -> ELIGIBLE, with a before/after diff.
* **Success condition:** Only the named slot changes; unchanged slots persist; tool calls match the dependency rule; EMI values equal the references ₹39,134 and ₹29,717; the verdict flips to NOT ELIGIBLE and back to ELIGIBLE; alternatives equal ₹12,26,000 and 65 months.
* **Actual result in this run:** PASS — stage=QUOTED; slots=monthly_income=80000, loan_amount=1500000, tenure_months=72; EMI=₹29,717; rate=12.50%; eligible=True; successful writes=0

## UC4 — Rules questions answered with citations mid-conversation (retrieval) without losing state

* **Goal:** Ask about the loan rules while the quote is half-built; get cited answers from the sample policy sheet and then carry on exactly where the conversation stopped.
* **User input:** “I want a loan of 4 lakh” (+ 5 more turns)
* **Prior context:** The amount (₹4,00,000) is already known; the assistant is waiting for the income when the user interrupts.
* **Expected system action:** search_policy retrieves the matching passage (retrieval, cited by ID). A rate question with a tenure also calls lookup_interest_rate and must NOT change the stored tenure. The pending question (income) is re-asked afterwards.
* **Expected response:** Passage R-INC-01 (minimum ₹25,000); the 36-month rate 11.50% plus the R-RATE-01 rate card; later M-EMI-01 (the formula). Each answer is followed by the open question.
* **Success condition:** Answers cite the correct passage IDs and contain the numbers from rules.json; the stored slots do not change during questions; the pending slot question persists; the final quote EMI equals the reference ₹13,190.
* **Actual result in this run:** PASS — stage=QUOTED; slots=monthly_income=40000, loan_amount=400000, tenure_months=36; EMI=₹13,190; rate=11.50%; eligible=True; successful writes=0

## UC5 — Confirm-then-submit (write action) and application status lookup

* **Goal:** Turn an eligible quote into a (mock) loan application, only after explicit confirmation, and verify it by looking it up.
* **User input:** “I earn 90k a month. I need 8 lakh for 5 years” (+ 4 more turns)
* **Prior context:** Turn 1 produces an eligible quote (₹90,000/month, ₹8,00,000, 60 months).
* **Expected system action:** 'submit' makes the assistant ask for confirmation and calls NO write tool. 'yes' calls submit_application (write, confirmed=True) which returns an application ID; get_application_status (lookup) then finds the stored record and a seeded synthetic one.
* **Expected response:** Confirmation summary; then 'Done' with application ID LN-100004 and status SUBMITTED; then the stored details; then the seeded record LN-100001.
* **Success condition:** Zero writes before the user says yes, exactly one write after; the ID shown (LN-100004) equals the backend record; the status lookup returns the same figures (EMI ₹17,998); the user can review a summary at the end.
* **Actual result in this run:** PASS — stage=SUBMITTED; slots=monthly_income=90000, loan_amount=800000, tenure_months=60; EMI=₹17,998; rate=12.50%; eligible=True; applications=LN-100004; successful writes=1
