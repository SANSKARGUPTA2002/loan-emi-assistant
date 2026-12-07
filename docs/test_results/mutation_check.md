# Mutation check

`python scripts/mutation_check.py` plants one deliberate bug at a time in a temporary copy of the code and runs the full test suite.
A bug is *killed* when at least one test fails.

| # | Planted bug | Result |
|---|---|---|
| 1 | EMI limit boundary: <= becomes < | KILLED |
| 2 | minimum income boundary: >= becomes > | KILLED |
| 3 | amount minimum boundary: < becomes <= | KILLED |
| 4 | rate slab boundary off by one | KILLED |
| 5 | EMI rounding: half-up becomes floor | KILLED |
| 6 | total interest computed wrongly | KILLED |
| 7 | write tool no longer needs confirmation | KILLED |
| 8 | tool argument validation skipped | KILLED |
| 9 | service stops re-checking eligibility on submit | KILLED |
| 10 | unknown application returns a made-up record | KILLED |
| 11 | application IDs skip a number | KILLED |
| 12 | dialogue: ineligible quotes can be submitted | KILLED |
| 13 | dialogue: a correction does not mark the quote stale | KILLED |
| 14 | dialogue: values are not validated | KILLED |
| 15 | dialogue: pending confirmation survives a change | KILLED |
| 16 | dialogue: 'yes' writes without a prior confirmation prompt | KILLED |
| 17 | NLU: 'earn' no longer signals income | KILLED |
| 18 | NLG: success message shows the wrong application ID | KILLED |
| 19 | dialogue: any sentence containing 'submit' counts as consent | KILLED |
| 20 | dialogue: a relative decrease is applied as an increase | KILLED |
| 21 | dialogue: request id ignores the reset epoch | KILLED |
| 22 | service: a replayed request id with different details is accepted | KILLED |
| 23 | NLU: an EMI budget is read as income or amount | KILLED |
| 24 | dialogue: a custom interest rate is silently ignored | KILLED |
| 25 | NLG: absurdly large figures are echoed digit by digit | KILLED |
| 26 | grounding checker accepts every figure | KILLED |

**26 of 26 planted bugs were detected.**
