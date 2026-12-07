# UC3 — User corrections: amount then tenure, with dependent values re-checked

*Type:* use_case  |  *Result:* PASS  |  *Checks:* 40/40

**Goal:** Change the loan amount and then the tenure after seeing a quote; everything that depends on the change must be recomputed and the verdict must follow.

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

Checks: ✔ stage; ✔ slot monthly_income; ✔ slot loan_amount; ✔ slot tenure_months; ✔ quote.emi; ✔ quote.eligible

### Turn 2

**User:** make it 15 lakh instead

```text
[tool] calculate_emi(principal=1500000, annual_rate_pct=11.50, tenure_months=48) -> annual_rate_pct=11.50, emi=39134
[tool] check_eligibility(monthly_income=80000, loan_amount=1500000, tenure_months=48) -> annual_rate_pct=11.50, emi=39134, eligible=False
```

**Assistant** *(stage: QUOTED)*

```text
Updated loan amount: ₹6,00,000 → ₹15,00,000.

Re-checked because of this change: the EMI and your eligibility; the rate is unchanged.

What changed since the previous quote:
  • Loan amount: ₹6,00,000 → ₹15,00,000
  • EMI: ₹15,653 → ₹39,134 (+₹23,481)
  • Eligibility: ELIGIBLE ✓ → NOT ELIGIBLE ✗

Here is your sample quote (Sample Personal Loan, synthetic data):
  • Loan amount : ₹15,00,000
  • Tenure      : 48 months (4 years)
  • Interest    : 11.50% p.a. (rate card RC-2, 25–48 months)
  • Monthly EMI : ₹39,134
  • Total interest ₹3,78,432 · total payable ₹18,78,432
  • EMI vs income: 48.9% of ₹80,000/month (limit 40% = ₹32,000)
Eligibility: NOT ELIGIBLE ✗
  ✗ R-FOIR-01: EMI ₹39,134 is 48.9% of income; limit 40% = ₹32,000
  ✓ Passed: R-AMT-01, R-TEN-01, R-INC-01
What would work under the same rules:
  • Keep 48 months → borrow up to ₹12,26,000.
  • Keep ₹15,00,000 → choose a tenure of 65 months (5 years 5 months).

Change the amount, tenure or income to see a new quote, or ask about the rules.
```

Checks: ✔ reply contains 'Updated loan amount: ₹6,00,000 → ₹15,00,000.'; ✔ reply contains 'the rate is unchanged'; ✔ reply contains 'EMI: ₹15,653 → ₹39,134'; ✔ reply contains 'NOT ELIGIBLE ✗'; ✔ reply contains 'R-FOIR-01'; ✔ reply contains 'borrow up to ₹12,26,000'; ✔ reply contains '65 months (5 years 5 months)'; ✔ stage; ✔ slot monthly_income; ✔ slot loan_amount; ✔ slot tenure_months; ✔ quote.emi; ✔ quote.annual_rate_pct; ✔ quote.eligible; ✔ quote.emi_to_income_pct; ✔ quote.max_amount_same_tenure; ✔ quote.min_tenure_same_amount; ✔ tool calls (in order); ✔ NLU acts include

### Turn 3

**User:** what about 6 years?

```text
[tool] lookup_interest_rate(tenure_months=72) -> annual_rate_pct=12.50
[tool] calculate_emi(principal=1500000, annual_rate_pct=12.50, tenure_months=72) -> annual_rate_pct=12.50, emi=29717
[tool] check_eligibility(monthly_income=80000, loan_amount=1500000, tenure_months=72) -> annual_rate_pct=12.50, emi=29717, eligible=True
```

**Assistant** *(stage: QUOTED)*

```text
Updated tenure: 48 months (4 years) → 72 months (6 years).

Re-checked because of this change: the interest rate (looked up again for the new tenure), the EMI and your eligibility.

What changed since the previous quote:
  • Tenure: 48 → 72 months
  • Interest rate: 11.50% → 12.50%
  • EMI: ₹39,134 → ₹29,717 (−₹9,417)
  • Eligibility: NOT ELIGIBLE ✗ → ELIGIBLE ✓

Here is your sample quote (Sample Personal Loan, synthetic data):
  • Loan amount : ₹15,00,000
  • Tenure      : 72 months (6 years)
  • Interest    : 12.50% p.a. (rate card RC-3, 49–84 months)
  • Monthly EMI : ₹29,717
  • Total interest ₹6,39,624 · total payable ₹21,39,624
  • EMI vs income: 37.1% of ₹80,000/month (limit 40% = ₹32,000)
Eligibility: ELIGIBLE ✓
  ✓ Passed: R-AMT-01, R-TEN-01, R-INC-01, R-FOIR-01

You can change the amount, tenure or income, ask about the rules, or say “submit” to apply.
```

Checks: ✔ reply contains 'Updated tenure: 48 months (4 years) → 72 months (6 years).'; ✔ reply contains 'looked up again for the new tenure'; ✔ reply contains 'Interest rate: 11.50% → 12.50%'; ✔ reply contains 'EMI: ₹39,134 → ₹29,717'; ✔ reply contains 'NOT ELIGIBLE ✗ → ELIGIBLE ✓'; ✔ stage; ✔ slot monthly_income; ✔ slot loan_amount; ✔ slot tenure_months; ✔ quote.emi; ✔ quote.annual_rate_pct; ✔ quote.slab_id; ✔ quote.eligible; ✔ quote.emi_to_income_pct; ✔ tool calls (in order)

**Final state:** stage=QUOTED; slots=monthly_income=80000, loan_amount=1500000, tenure_months=72; EMI=₹29,717; rate=12.50%; eligible=True; successful writes=0
