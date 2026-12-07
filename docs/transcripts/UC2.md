# UC2 — Guided multi-turn slot filling with a missing detail and an invalid value

*Type:* use_case  |  *Result:* PASS  |  *Checks:* 43/43

**Goal:** Be guided, one question at a time, to a quote when the user starts with only 'I need a loan'; an invalid amount must be rejected with the rule that was broken.

### Turn 1

**User:** I need a loan

**Assistant** *(stage: COLLECTING)*

```text
Sure, I can calculate that. I'll ask for three details, one at a time (or give me all of them in one message).

What is your gross monthly income (before tax)? For example “60000”, “60k per month” or “12 lakh per year”.
```

Checks: ✔ reply contains 'What is your gross monthly income'; ✔ stage; ✔ slot monthly_income; ✔ slot loan_amount; ✔ slot tenure_months; ✔ tool calls (in order); ✔ awaiting

### Turn 2

**User:** 50000

**Assistant** *(stage: COLLECTING)*

```text
Got it — monthly income ₹50,000.

How much do you want to borrow? The Sample Personal Loan covers ₹50,000–₹25,00,000. For example “5 lakh”.
```

Checks: ✔ reply contains 'Got it — monthly income ₹50,000.'; ✔ reply contains 'How much do you want to borrow?'; ✔ stage; ✔ slot monthly_income; ✔ slot loan_amount; ✔ slot tenure_months; ✔ tool calls (in order); ✔ awaiting

### Turn 3

**User:** ₹30,000

**Assistant** *(stage: COLLECTING)*

```text
₹30,000 is below the minimum loan amount of ₹50,000 (rule R-AMT-01). Please give an amount between ₹50,000 and ₹25,00,000.
```

Checks: ✔ reply contains '₹30,000 is below the minimum loan amount of ₹50,000'; ✔ reply contains 'R-AMT-01'; ✔ reply contains 'between ₹50,000 and ₹25,00,000'; ✔ stage; ✔ slot monthly_income; ✔ slot loan_amount; ✔ tool calls (in order); ✔ awaiting

### Turn 4

**User:** 5 lakh

**Assistant** *(stage: COLLECTING)*

```text
Got it — loan amount ₹5,00,000.

For how long would you like to repay it? Allowed: 12–84 months (1–7 years). For example “3 years” or “36 months”.
```

Checks: ✔ reply contains 'Got it — loan amount ₹5,00,000.'; ✔ reply contains 'For how long would you like to repay'; ✔ stage; ✔ slot monthly_income; ✔ slot loan_amount; ✔ slot tenure_months; ✔ tool calls (in order); ✔ awaiting

### Turn 5

**User:** 3 years

```text
[tool] lookup_interest_rate(tenure_months=36) -> annual_rate_pct=11.50
[tool] calculate_emi(principal=500000, annual_rate_pct=11.50, tenure_months=36) -> annual_rate_pct=11.50, emi=16488
[tool] check_eligibility(monthly_income=50000, loan_amount=500000, tenure_months=36) -> annual_rate_pct=11.50, emi=16488, eligible=True
```

**Assistant** *(stage: QUOTED)*

```text
Got it — tenure 36 months (3 years).

Here is your sample quote (Sample Personal Loan, synthetic data):
  • Loan amount : ₹5,00,000
  • Tenure      : 36 months (3 years)
  • Interest    : 11.50% p.a. (rate card RC-2, 25–48 months)
  • Monthly EMI : ₹16,488
  • Total interest ₹93,568 · total payable ₹5,93,568
  • EMI vs income: 33.0% of ₹50,000/month (limit 40% = ₹20,000)
Eligibility: ELIGIBLE ✓
  ✓ Passed: R-AMT-01, R-TEN-01, R-INC-01, R-FOIR-01

You can change the amount, tenure or income, ask about the rules, or say “submit” to apply.
```

Checks: ✔ reply contains 'Monthly EMI : ₹16,488'; ✔ reply contains 'ELIGIBLE ✓'; ✔ stage; ✔ slot monthly_income; ✔ slot loan_amount; ✔ slot tenure_months; ✔ quote.emi; ✔ quote.annual_rate_pct; ✔ quote.eligible; ✔ quote.emi_to_income_pct; ✔ tool calls (in order); ✔ awaiting

**Final state:** stage=QUOTED; slots=monthly_income=50000, loan_amount=500000, tenure_months=36; EMI=₹16,488; rate=11.50%; eligible=True; successful writes=0
