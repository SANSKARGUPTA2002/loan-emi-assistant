# UC1 — One-shot quote from a single multi-detail message

*Type:* use_case  |  *Result:* PASS  |  *Checks:* 23/23

**Goal:** Get an EMI and an eligibility verdict without answering any follow-up question.

### Turn 1

**User:** I earn 80,000 a month and need a 6 lakh loan for 4 years

```text
[tool] lookup_interest_rate(tenure_months=48) -> annual_rate_pct=11.50
[tool] calculate_emi(principal=600000, annual_rate_pct=11.50, tenure_months=48) -> annual_rate_pct=11.50, emi=15653
[tool] check_eligibility(monthly_income=80000, loan_amount=600000, tenure_months=48) -> annual_rate_pct=11.50, emi=15653, eligible=True
```

**Assistant** *(stage: QUOTED)*

```text
Got it — monthly income ₹80,000, loan amount ₹6,00,000, tenure 48 months (4 years).

Here is your sample quote (Sample Personal Loan, synthetic data):
  • Loan amount : ₹6,00,000
  • Tenure      : 48 months (4 years)
  • Interest    : 11.50% p.a. (rate card RC-2, 25–48 months)
  • Monthly EMI : ₹15,653
  • Total interest ₹1,51,344 · total payable ₹7,51,344
  • EMI vs income: 19.6% of ₹80,000/month (limit 40% = ₹32,000)
Eligibility: ELIGIBLE ✓
  ✓ Passed: R-AMT-01, R-TEN-01, R-INC-01, R-FOIR-01

You can change the amount, tenure or income, ask about the rules, or say “submit” to apply.
```

Checks: ✔ reply contains 'Got it — monthly income ₹80,000, loan amount ₹6,00,000, tenure 48 months (4 years).'; ✔ reply contains 'Monthly EMI : ₹15,653'; ✔ reply contains '11.50% p.a.'; ✔ reply contains '19.6% of ₹80,000/month'; ✔ reply contains 'ELIGIBLE ✓'; ✔ reply does not contain 'NOT ELIGIBLE'; ✔ reply does not contain 'How much'; ✔ reply does not contain 'What is your'; ✔ stage; ✔ slot monthly_income; ✔ slot loan_amount; ✔ slot tenure_months; ✔ quote.emi; ✔ quote.annual_rate_pct; ✔ quote.slab_id; ✔ quote.total_payable; ✔ quote.total_interest; ✔ quote.emi_to_income_pct; ✔ quote.eligible; ✔ tool calls (in order); ✔ awaiting; ✔ successful write calls so far; ✔ NLU acts include

**Final state:** stage=QUOTED; slots=monthly_income=80000, loan_amount=600000, tenure_months=48; EMI=₹15,653; rate=11.50%; eligible=True; successful writes=0
