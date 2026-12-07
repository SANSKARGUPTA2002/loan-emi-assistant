# UC4 — Rules questions answered with citations mid-conversation (retrieval) without losing state

*Type:* use_case  |  *Result:* PASS  |  *Checks:* 40/40

**Goal:** Ask about the loan rules while the quote is half-built; get cited answers from the sample policy sheet and then carry on exactly where the conversation stopped.

### Turn 1

**User:** I want a loan of 4 lakh

**Assistant** *(stage: COLLECTING)*

```text
Got it — loan amount ₹4,00,000.

What is your gross monthly income (before tax)? For example “60000”, “60k per month” or “12 lakh per year”.
```

Checks: ✔ stage; ✔ slot monthly_income; ✔ slot loan_amount; ✔ slot tenure_months; ✔ awaiting

### Turn 2

**User:** what's the minimum income needed?

```text
[tool] search_policy(query=what's the minimum income needed?) -> top_match=R-INC-01
```

**Assistant** *(stage: COLLECTING)*

```text
From the sample policy sheet:
  [R-INC-01] Minimum income: Applicants need a gross monthly income of at least ₹25,000. Changing the loan amount or tenure cannot offset an income below this minimum.

What is your gross monthly income (before tax)? For example “60000”, “60k per month” or “12 lakh per year”.
```

Checks: ✔ reply contains '[R-INC-01]'; ✔ reply contains 'at least ₹25,000'; ✔ reply contains 'What is your gross monthly income'; ✔ stage; ✔ slot loan_amount; ✔ slot monthly_income; ✔ tool calls (in order); ✔ awaiting; ✔ NLU acts include

### Turn 3

**User:** what's the interest rate for 3 years?

```text
[tool] lookup_interest_rate(tenure_months=36) -> annual_rate_pct=11.50
[tool] search_policy(query=what's the interest rate for 3 years?) -> top_match=R-RATE-01
```

**Assistant** *(stage: COLLECTING)*

```text
For a tenure of 36 months (3 years) the rate is 11.50% p.a. (rate card RC-2, 25–48 months).

From the sample policy sheet:
  [R-RATE-01] Interest rate card: The annual interest rate depends only on the tenure: 12–24 months: 10.50% p.a. (RC-1); 25–48 months: 11.50% p.a. (RC-2); 49–84 months: 12.50% p.a. (RC-3). The rate is looked up from this card; it cannot be negotiated or overridden in this assistant.

What is your gross monthly income (before tax)? For example “60000”, “60k per month” or “12 lakh per year”.
```

Checks: ✔ reply contains 'For a tenure of 36 months (3 years) the rate is 11.50% p.a.'; ✔ reply contains '[R-RATE-01]'; ✔ reply contains 'What is your gross monthly income'; ✔ stage; ✔ slot loan_amount; ✔ slot tenure_months; ✔ tool calls (in order); ✔ awaiting

### Turn 4

**User:** I earn 40k per month

**Assistant** *(stage: COLLECTING)*

```text
Got it — monthly income ₹40,000.

For how long would you like to repay it? Allowed: 12–84 months (1–7 years). For example “3 years” or “36 months”.
```

Checks: ✔ reply contains 'Got it — monthly income ₹40,000.'; ✔ slot monthly_income; ✔ slot loan_amount; ✔ slot tenure_months; ✔ awaiting

### Turn 5

**User:** 36 months

```text
[tool] lookup_interest_rate(tenure_months=36) -> annual_rate_pct=11.50
[tool] calculate_emi(principal=400000, annual_rate_pct=11.50, tenure_months=36) -> annual_rate_pct=11.50, emi=13190
[tool] check_eligibility(monthly_income=40000, loan_amount=400000, tenure_months=36) -> annual_rate_pct=11.50, emi=13190, eligible=True
```

**Assistant** *(stage: QUOTED)*

```text
Got it — tenure 36 months (3 years).

Here is your sample quote (Sample Personal Loan, synthetic data):
  • Loan amount : ₹4,00,000
  • Tenure      : 36 months (3 years)
  • Interest    : 11.50% p.a. (rate card RC-2, 25–48 months)
  • Monthly EMI : ₹13,190
  • Total interest ₹74,840 · total payable ₹4,74,840
  • EMI vs income: 33.0% of ₹40,000/month (limit 40% = ₹16,000)
Eligibility: ELIGIBLE ✓
  ✓ Passed: R-AMT-01, R-TEN-01, R-INC-01, R-FOIR-01

You can change the amount, tenure or income, ask about the rules, or say “submit” to apply.
```

Checks: ✔ stage; ✔ slot monthly_income; ✔ slot loan_amount; ✔ slot tenure_months; ✔ quote.emi; ✔ quote.eligible; ✔ quote.annual_rate_pct; ✔ tool calls (in order)

### Turn 6

**User:** how is EMI calculated?

```text
[tool] search_policy(query=how is EMI calculated?) -> top_match=M-EMI-01
```

**Assistant** *(stage: QUOTED)*

```text
From the sample policy sheet:
  [M-EMI-01] How the EMI is calculated: EMI = P × r × (1+r)^n ÷ ((1+r)^n − 1), where P is the loan amount, r is the monthly rate (annual rate ÷ 12 ÷ 100) and n is the tenure in months. Total payable = EMI × n and total interest = total payable − P. EMIs are rounded to the nearest rupee.

You can change the amount, tenure or income, ask about the rules, or say “submit” to apply.
```

Checks: ✔ reply contains '[M-EMI-01]'; ✔ reply contains 'EMI = P × r × (1+r)^n'; ✔ stage; ✔ quote.emi; ✔ tool calls (in order)

**Final state:** stage=QUOTED; slots=monthly_income=40000, loan_amount=400000, tenure_months=36; EMI=₹13,190; rate=11.50%; eligible=True; successful writes=0
