"""Seeded random conversation generator used by the invariant tests and the evaluation script.

The utterance pool deliberately mixes valid input, invalid values, ambiguity, questions, confirmations and
gibberish; ``random_conversation`` usually starts from a plausible opening so the walk reaches quotes and the
confirmation/write path often (checked by a vacuity guard in tests/test_invariants.py).
"""
import random

POOL = [
    "hi", "hello there", "help", "thanks", "bye", "summary", "new quote", "start over", "retry", "yes", "no", "cancel",
    "submit", "submit it", "apply now", "go ahead", "yes please", "no thanks", "I need a loan", "check my eligibility",
    "I earn 80,000 a month and need a 6 lakh loan for 4 years", "I earn 20k per month and want 2 lakh for 3 years",
    "my salary is 60000", "monthly", "yearly", "per year", "12 lakh", "5", "36", "5 lakh", "3 years", "60 months",
    "make it 15 lakh instead", "what about 6 years?", "make it 5", "make it longer", "increase the amount",
    "increase the loan by 2 lakh", "reduce it by 50 lakh", "extend the tenure by 12 months", "shorten the tenure by 6 months",
    "what's the minimum income?", "how is EMI calculated?", "what is the interest rate for 5 years?", "what if the rate is 9%?",
    "what documents do I need?", "can I get a lower rate?", "I can afford an EMI of 20k", "status LN-100001", "status LN-999999",
    "what is the status of my application", "LN-100002", "I want a home loan", "what's the weather", "tell me a joke",
    "asdf", "", "   ", "-5 lakh", "0 months", "I need between 5 and 7 lakh", "5 lakh or 6 lakh", "1.7 years", "x" * 600,
    "I need 5 lakh, no wait, 6 lakh", "ten lakh for five years, I earn fifty thousand a month", "12 LPA", "one point five lakh",
    "no, make it 7 lakh", "yes, make it 4 lakh", "I earn 1 crore a month", "loan of 40 lakh", "tenure 10 years",
]


# Phrasings found by an independent AI QA review (relative changes, EMI budgets, rate statements, consent edge
# cases, status questions, huge numbers, p.a./p.m.). They are in the pool so the fuzz test keeps exercising them.
POOL_REALISTIC = [
    "wait, don't submit", "I don't want to submit", "is it safe to submit?", "should I submit?", "again?",
    "extend the tenure by 2", "increase the tenure by 1", "reduce the tenure by 1", "cut the tenure by 6",
    "lengthen the tenure by 2 years", "go up by 2 lakh", "bring it down by 1 lakh", "take off 1 lakh",
    "slash the loan by 2 lakh", "+1 lakh", "stretch the tenure by 1 year", "can I get 2 lakh more?",
    "bump up the amount by 1 lakh", "increase the tenure by 2 years", "I can afford 14000 a month", "EMI 12000 per month",
    "reduce the EMI by 2000", "I want EMI of 12000", "EMI should not exceed 15000", "I want 9% interest",
    "what is the EMI at 9% for 6 lakh for 4 years?", "my bank offers 9% so give me that", "90000",
    "i earn 7.2 lakh p.a., need 1 lakh for 12 months", "p.m.", "raise my income by 10k per month",
    "my salary increased by 10000", "status", "check status", "what's the status of my loan", "is my loan approved?",
    "status of my loan", "actually my salary is 90k", "make it 8 lakh", "can I prepay?", "which tenure is best?",
    "what is the total amount payable?", "blah blah", "I earn " + "9" * 30 + " per month", "9" * 22 + " lakh",
    "I need " + "9" * 30 + " rupees for 3 years", "I'd like to reduce the tenure to 3 years", "tenure 5 years please",
    "loan amount 10 lakh and tenure 7 years", "my income is now 1 lakh per month", "let me try 12 lakh over 8 years",
    "what would the EMI be for 9 lakh?", "ok what if I pay it over 84 months", "reduce amount to 50,000",
    "set the loan to 25 lakh", "make it 7 lakh and 5 years", "what about 36 months?", "I want 4 lakh instead",
    "lower it to 5 lakh", "change the loan amount to 9 lakh", "make the tenure 6 years",
]
POOL = POOL + POOL_REALISTIC


OPENERS = [
    "I earn 90k a month. I need 8 lakh for 5 years", "I earn 80,000 a month and need a 6 lakh loan for 4 years",
    "income 60k per month, loan 7 lakh, 5 years", "I earn 20k per month and want 2 lakh for 3 years", "I need a loan",
]
CONFIRMERS = ["submit", "yes", "submit it", "yes", "confirm", "retry", "no", "cancel"]


def random_message(rng: random.Random) -> str:
    kind = rng.random()
    if kind < 0.20:
        return rng.choice(CONFIRMERS)  # makes the walk reach the confirmation / write path often
    if kind < 0.60:
        return rng.choice(POOL)
    if kind < 0.70:
        return f"I earn {rng.choice([5, 20, 25, 40, 60, 90, 150, 500])}k per month"
    if kind < 0.82:
        return rng.choice([f"make it {rng.choice([0.2, 0.5, 1, 3, 5, 8, 12, 20, 24, 30, 40])} lakh",
                           f"I need {rng.choice([1, 2, 6, 10, 25, 26])} lakh"])
    if kind < 0.93:
        return rng.choice([f"{rng.choice([1, 2, 3, 5, 6, 7, 8, 10])} years", f"{rng.choice([6, 11, 12, 24, 36, 48, 60, 84, 85, 100])} months"])
    return f"I earn {rng.choice([30, 50, 80])}k a month, need {rng.choice([2, 5, 9, 15])} lakh for {rng.choice([2, 3, 5, 7])} years"


def random_conversation(rng: random.Random, steps: int):
    yield rng.choice(OPENERS) if rng.random() < 0.7 else random_message(rng)
    for _ in range(steps - 1):
        yield random_message(rng)
