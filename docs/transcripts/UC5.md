# UC5 — Confirm-then-submit (write action) and application status lookup

*Type:* use_case  |  *Result:* PASS  |  *Checks:* 37/37

**Goal:** Turn an eligible quote into a (mock) loan application, only after explicit confirmation, and verify it by looking it up.

### Turn 1

**User:** I earn 90k a month. I need 8 lakh for 5 years

```text
[tool] lookup_interest_rate(tenure_months=60) -> annual_rate_pct=12.50
[tool] calculate_emi(principal=800000, annual_rate_pct=12.50, tenure_months=60) -> annual_rate_pct=12.50, emi=17998
[tool] check_eligibility(monthly_income=90000, loan_amount=800000, tenure_months=60) -> annual_rate_pct=12.50, emi=17998, eligible=True
```

**Assistant** *(stage: QUOTED)*

```text
Got it — monthly income ₹90,000, loan amount ₹8,00,000, tenure 60 months (5 years).

Here is your sample quote (Sample Personal Loan, synthetic data):
  • Loan amount : ₹8,00,000
  • Tenure      : 60 months (5 years)
  • Interest    : 12.50% p.a. (rate card RC-3, 49–84 months)
  • Monthly EMI : ₹17,998
  • Total interest ₹2,79,880 · total payable ₹10,79,880
  • EMI vs income: 20.0% of ₹90,000/month (limit 40% = ₹36,000)
Eligibility: ELIGIBLE ✓
  ✓ Passed: R-AMT-01, R-TEN-01, R-INC-01, R-FOIR-01

You can change the amount, tenure or income, ask about the rules, or say “submit” to apply.
```

Checks: ✔ stage; ✔ quote.emi; ✔ quote.annual_rate_pct; ✔ quote.eligible; ✔ quote.emi_to_income_pct; ✔ successful write calls so far

### Turn 2

**User:** submit it

**Assistant** *(stage: CONFIRMING)*

```text
Please confirm. I will create this sample loan application in the mock bank system:
  • ₹8,00,000 for 60 months (5 years) at 12.50% p.a. — EMI ₹17,998
  • Monthly income on record: ₹90,000
Nothing is sent to a real bank. Reply “yes” to confirm or “no” to cancel (you can also change a detail first).
```

Checks: ✔ reply contains 'Please confirm.'; ✔ reply contains '₹8,00,000 for 60 months (5 years) at 12.50% p.a. — EMI ₹17,998'; ✔ reply contains 'Reply “yes” to confirm'; ✔ reply does not contain 'Application ID'; ✔ stage; ✔ tool calls (in order); ✔ awaiting; ✔ successful write calls so far; ✔ applications created

### Turn 3

**User:** yes

```text
[tool] submit_application(request_id=scn-uc5:0:1:d1d4593d, monthly_income=90000, loan_amount=800000, tenure_months=60) -> annual_rate_pct=12.50, emi=17998, application_id=LN-100004, status=SUBMITTED
```

**Assistant** *(stage: SUBMITTED)*

```text
Done — your sample application has been created in the mock system.
  • Application ID : LN-100004
  • Status         : SUBMITTED (mock system)
  • Details        : ₹8,00,000 · 60 months · 12.50% · EMI ₹17,998
  • Created at     : 2026-11-30T10:00:00
Next: check it any time with “status LN-100004”, or say “new quote” to start another.
```

Checks: ✔ reply contains 'Application ID : LN-100004'; ✔ reply contains 'Status         : SUBMITTED (mock system)'; ✔ reply contains 'EMI ₹17,998'; ✔ reply contains '2026-11-30T10:00:00'; ✔ stage; ✔ tool calls (in order); ✔ awaiting; ✔ successful write calls so far; ✔ applications created

### Turn 4

**User:** status LN-100004

```text
[tool] get_application_status(application_id=LN-100004) -> annual_rate_pct=12.50, emi=17998, application_id=LN-100004, status=SUBMITTED
```

**Assistant** *(stage: SUBMITTED)*

```text
Application LN-100004 was found in the mock system (created in this system):
  • Status  : SUBMITTED
  • Loan    : ₹8,00,000 for 60 months (5 years) at 12.50% — EMI ₹17,998
  • Income on record: ₹90,000 per month
  • Created : 2026-11-30T10:00:00
  Status held in the mock system; not a decision by any real bank.

Anything else? Say “new quote” to start another, or “status LN-…” to check an application.
```

Checks: ✔ reply contains 'Application LN-100004 was found'; ✔ reply contains 'Status  : SUBMITTED'; ✔ reply contains 'EMI ₹17,998'; ✔ reply contains 'created in this system'; ✔ tool calls (in order); ✔ successful write calls so far

### Turn 5

**User:** summary

**Assistant** *(stage: SUBMITTED)*

```text
Summary so far (turn 5):
  • Monthly income: ₹90,000 per month
  • Loan amount   : ₹8,00,000
  • Tenure        : 60 months (5 years)
  • Latest quote : EMI ₹17,998 at 12.50% — ELIGIBLE ✓
  • Applications : LN-100004

Anything else? Say “new quote” to start another, or “status LN-…” to check an application.
```

Checks: ✔ reply contains 'Summary so far'; ✔ reply contains 'Monthly income'; ✔ reply contains '₹90,000 per month'; ✔ reply contains 'EMI ₹17,998'; ✔ reply contains 'Applications : LN-100004'; ✔ stage; ✔ tool calls (in order)

**Final state:** stage=SUBMITTED; slots=monthly_income=90000, loan_amount=800000, tenure_months=60; EMI=₹17,998; rate=12.50%; eligible=True; applications=LN-100004; successful writes=1
