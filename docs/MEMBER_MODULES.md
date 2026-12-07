# Four technical modules, three members: who owns what and how each owner can explain it

The assignment (D5) asks for *a real technical module per member*, with files/functions, commits, a challenge and its
resolution, and for each member to **explain and run their module in the video**. The code base is split into four modules of
comparable size and depth (about 700–770 lines of application code each, plus their tests). Colours match the architecture
diagrams. Exact signatures are in [`MODULE_INTERFACES.md`](MODULE_INTERFACES.md).

The group has **three members**, so the four modules are shared like this: **Member 1 – Sanskar Gupta (2025AA05558) owns Modules 1 and 2**,
**Member 2 – Vashishtha Jhunjunwala (2025AA05573) owns Module 3** and **Member 3 – Akanksha Bhalla (2025AA05221) owns Module 4**.
Every module has exactly one owner, and the owner is the person who uploads its files, explains it and runs it in the video.

> **Quick versions of every drill:** `python scripts/mutation_check.py --list` numbers the planted bugs and `python scripts/mutation_check.py --only <number or words>` plants one in a throw-away copy and shows which tests fail (a few seconds, nothing is edited).
>
> **Please read this first.** Most of this code was drafted with an AI assistant (see the disclosure in the README and the
> report). The brief says blind copying is penalised and that every member must be able to explain, run and defend the module
> credited to them. Each section below therefore ends with **drills** – small, safe experiments that make you *run* your
> module, *break* it on purpose, watch the test that protects it fail, and fix it. Do them yourself, in your own words and
> commits; do not present someone else's explanation as your own. All drills were verified before being written down.

| | Module | Owner | Application files | Tests / data it owns |
|---|---|---|---|---|
| **1** | Language understanding (NLU) and its evaluation | Sanskar Gupta (Member 1) | `textnum.py`, `nlu.py`, `evaluation.py` | `tests/test_nlu.py`, `tests/test_textnum.py`, `tests/data/nlu_cases.json` |
| **2** | Dialogue management, state, facade | Sanskar Gupta (Member 1) | `dialogue.py`, `state.py`, `models.py`, `assistant.py`, `config.py` | `tests/test_state.py`, `tests/test_invariants.py`, `tests/invariants.py`, `tests/fuzzing.py` |
| **3** | Back-end services, rules, tool layer | Vashishtha Jhunjunwala (Member 2) | `backend/*.py`, `tools.py`, `errors.py`, `formatting.py`, `data/*.json` | `tests/test_emi.py`, `tests/test_rules_eligibility.py`, `tests/test_backend.py`, `tests/test_knowledge.py` |
| **4** | Response generation, interfaces, scenario harness | Akanksha Bhalla (Member 3) | `nlg.py`, `cli.py`, `server.py`, `web/index.html`, `scenarios.py` | `scenarios/*.json`, `tests/test_scenarios.py`, `tests/test_interfaces.py`, `tests/test_regressions.py` (shared: every member adds a test here when a defect is fixed), `scripts/*` |

---

## Module 1 — Language understanding (NLU) and its evaluation

**What it does.** Turns one message into *acts* (intents), *entities* (slot values) and *flags* (things to clarify).
`textnum.py` finds numbers: `6 lakh`, `₹5,00,000`, `50k`, `1.2 crore`, `12 LPA`, spelled-out (`ten lakh`, `one and a half lakh`,
`one point five lakh`), durations (`4 years`, `36 months`, `2 years 6 months`), ranges (`5-7 lakh`), application IDs.
`nlu.py` decides what each number *means* (income / loan amount / tenure) from the words around it and from the question the
assistant just asked.

**Key functions to be able to explain** – `textnum.find_mentions`, `words_to_digits`, `mark_ranges`; `nlu.RuleBasedNLU.parse`,
`_score_money` (cue scoring), `_left` / `_right` (clause windows), `_resolve_conflicts`, `_intents`; `evaluation.score_nlu`.

**Design decisions to explain (pick one for the video)**
* *Cue-window role assignment*: `earn/salary/income` or `a month / per annum` → income; `loan/need/borrow` → loan amount; a duration is always tenure; with no cue the number takes the slot just asked for, otherwise the loan amount.
* *Never guess*: a bare `5` that could be lakh or years, a range, two conflicting values and an income without a period all become questions, not assumptions. A unit-less tenure is only accepted when the allowed range leaves exactly one reading (`5` → 5 years because 5 months is below the minimum).
* *Why rules and not a model*: closed domain, exact numbers, explainable, no API key; the `parse()` interface lets an LLM replace it in Phase II.

**Run / show** – `python -m loan_assistant --trace` and type `I earn 80,000 a month and need a 6 lakh loan for 4 years` (the `[nlu ]` line shows acts/entities); `python -m unittest tests.test_nlu tests.test_textnum -v`; `python scripts/evaluate.py` (slot P/R/F1).

**Challenges that really came up while this module was built** (a starting point; describe the one you reproduce in your own words)
1. *Silent misparse.* `one point five lakh` was read as ₹5 lakh – the number-word parser converted only `five lakh`. Found by the labelled set, fixed with decimal-word parsing, regression case `N088`.
2. *Wrong dialogue act.* `no wait, 7 lakh` produced both `deny` and `correct_details`; `deny` is now only added when the message carries no slot value.
3. *Verb ambiguity (spotted at design time).* `make it 8 lakh` – `make` looks like “I make 50k a month”; avoided by relying on period cues (`a month`) instead of the verb.
4. *Relative changes read as absolute values* (found by an independent AI QA tester, DEF-13/14/20). `go up by 2 lakh` set the loan to ₹2 lakh and `increase the tenure by 1` shortened it to 12 months. Now the direction comes from the nearest increase/decrease word, a bare `by 2` asks for a unit, and an income difference is declined (cases `N090`–`N098`).
5. *EMI figures taken for income or loan amount* (DEF-15). `my emi is capped at 12000 a month` silently replaced the income. Now an EMI/instalment/monthly-payment figure is recognised on either side of the word (cases `N099`, `N100`, `N113`–`N120`); found by probing the first fix with 20 more phrasings.

**Drills**
* *D1.1* – in `nlu.py` delete `earn(?:s|ing|ed)?|` from `INCOME_CUE`. Run `python -m unittest tests.test_nlu`: 2 failures (income is no longer recognised from “I earn …”). Undo it.
* *D1.2* – in `nlu.py::_intents` remove `not entities and` from the `DENY` condition. Run the same tests: 3 failures (“no, make it 7 lakh” is now also a denial). Undo it.
* *D1.3* – in `textnum.py::words_to_digits` change `digit_words = "zero|one|two|…|nine"` to `digit_words = "zero"`. Run `python -m unittest tests.test_textnum tests.test_nlu`: 3 failures (“one point five lakh” is read as ₹5 lakh again). Undo it.
* *Own contribution (optional)* – write ten labelled utterances in your own wording (`N121`–`N130`) **before** running the program, record how many pass on the first run, and treat every failure honestly: fix the label, mark a documented limitation, or report a real bug.

---

## Module 2 — Dialogue management, conversation state and the facade

**What it does.** The policy that decides what to do with each message: guards, the confirmation gate, slot updates and
validation, dependency re-check, closing prompt; the `SessionState` that remembers everything; `LoanAssistant.respond()` that
wires the modules together and rolls back a failed turn.

**Key functions** – `dialogue.DialogueManager.handle` / `_respond` / `_apply_entity` / `_build_quote` / `_begin_submit` /
`_execute_submit` / `_prompt`; `state.SessionState.to_dict/from_dict`, `SessionStore`; `assistant.LoanAssistant.respond`.

**Design decisions to explain**
* *Explicit state*: `Stage` (NEW → COLLECTING → QUOTED → CONFIRMING → SUBMITTED) and one open question (`awaiting`) that is passed back into the NLU.
* *Dependency-aware recompute*: the rate depends only on the tenure, so it is looked up again only when the tenure changed (visible in the tool trace of UC3).
* *Confirmation means “the last thing I asked is yes/no”*: any attempt to change a detail withdraws a pending confirmation before the change is processed; an unrelated question keeps it open.
* *Idempotent write*: the request ID is `<session>:<epoch>:<quote version>:<fingerprint of the details>`. A retry after an outage reuses the key (so it can never create two applications), a *reset* conversation gets a new epoch, and a key replayed with different details is refused by the service instead of returning somebody else's record.
* *Consent is explicit*: only “yes/confirm/go ahead” or a message that is nothing but “submit” counts; `wait, don't submit` is a refusal and `is it safe to submit?` is a question.

**Run / show** – UC2 and UC3: `python -m loan_assistant --script demo/UC3.txt --trace`, then `/state` to show the memory; `python -m unittest tests.test_state tests.test_invariants -v`.

**Challenges that really came up** (found by the random-conversation invariant tests, not by hand-written cases)
1. *Overwritten question.* Asking “what's the status of my application?” while a confirmation was pending replaced the confirmation marker (and printed the question twice). Fix: a separate `asked_application_id` flag instead of re-using `awaiting`.
2. *Contradictory reply.* Answering a pending “per month or per year?” question with a new full statement (`12 LPA`) applied both values: “Got it — ₹2,50,000 … Updated ₹2,50,000 → ₹1,00,000”. Fix: the newest statement supersedes the question, and a slot changed twice in one turn is reported once.
3. *Stale consent.* Even an ambiguous change attempt must cancel a pending confirmation (invariant I7).
4. *A refusal that created an application* (found by an independent AI QA tester, DEF-11). `wait, don't submit` contains the word “submit”, which used to count as consent. Now consent needs an explicit yes or a bare “submit”, and a negated message is a `deny` (scenario `E9`, `tests/test_regressions.py::DEF11_ConsentGate`).
5. *Reset replayed the old write* (DEF-12). After “New conversation” the idempotency key was identical, so the next application was answered with “already submitted as LN-100004”. The session store now counts resets (`epoch`).

**Drills**
* *D2.1* – in `dialogue.py::_respond` replace `if s.stage == Stage.CONFIRMING and wants_change:` by `if False:`. Run `python -m unittest tests.test_scenarios tests.test_invariants`: 3 failures (scenario E5 and invariant I7). Undo it.
* *D2.2* – in the same function replace the two lines `if changed and s.quote is not None: s.quote_stale = True` by `if False: …`. Run `tests.test_scenarios`: 5 failures (UC3, E5, E7, E10, F5 – corrections no longer recompute). Undo it.
* *D2.3* – in `dialogue.py::_respond` replace `(Intent.SUBMIT in acts and bool(flags.get("plain_submit")))` by `(Intent.SUBMIT in acts)`. Run `python -m unittest tests.test_scenarios tests.test_regressions`: 2 failures (E9 and `test_questions_and_noise_keep_waiting_for_a_real_answer`). Undo it.
* *Own contribution (optional)* – pin the dependency-aware recompute with three tests in `tests/test_state.py`: an income change and an amount change must not look the rate up again, a tenure change must (no scenario changes only the income after a quote).

---

## Module 3 — Back-end services, business rules and the tool layer

**What it does.** The mock bank: rule book and validation, exact EMI maths, the eligibility engine with computed alternatives,
SQLite application store, TF-IDF policy retrieval, the six service operations, and the function-calling-style tool registry that
enforces “write needs confirmation”.

**Key functions** – `emi.emi_exact/emi/max_principal`; `rulebook.RuleBook.validate_slot/slab_for_tenure`;
`eligibility.evaluate/max_amount_for_tenure/shortest_tenure_for_amount`; `service.MockLoanService.*`; `store.ApplicationStore.create`;
`knowledge.PolicyKnowledgeBase.search`; `tools.ToolRegistry.call`.

**Design decisions to explain**
* *`Decimal` with half-up rounding*, and expected values in tests come from an *independent* float oracle plus two textbook values, so the tests do not just compare the code with itself.
* *Validation vs eligibility are different things*: ₹30,000 is an invalid loan amount (asked again, rule `R-AMT-01`); income of ₹20,000 is a valid input that is *ineligible* (`R-INC-01`).
* *The service never trusts its caller*: `submit_application` re-validates and re-checks eligibility; the registry refuses write tools without `confirmed=True`.
* *Alternatives are computed from the same rules*: largest eligible amount for the same tenure and the shortest eligible tenure for the same amount, checked by brute force in the tests.

**Run / show** – `python -m loan_assistant` then `/tools`; UC4/UC5/F1/F2 with `--trace` to show lookup vs write; `python -m unittest tests.test_emi tests.test_rules_eligibility tests.test_backend tests.test_knowledge -v`.

**Challenges that really came up**
1. *My own hand-calculated EMI was wrong by ₹1* (₹15,652 instead of ₹15,653) – the reason expected values now come from an independent oracle and boundary tests were added (income ₹41,220 → cap exactly ₹16,488 eligible; ₹41,219 → not).
2. *The EMI is not monotonic in tenure* because the rate steps up at slab boundaries (48 → 49 months raises the rate), so “shortest tenure” scans every allowed tenure and the wording avoids “at least”.
3. *Seed data consistency*: the three synthetic applications first carried approximate EMIs; they are now computed with the same formula.
4. *A replayed request ID with different details* used to return the old record as a “duplicate” (found while chasing DEF-12). `submit_application` now raises `InvalidRequest`; found as a blind spot by the mutation check, pinned in `tests/test_backend.py`.

**Drills**
* *D3.1* – in `backend/eligibility.py` change `foir_ok = emi_value <= cap` to `<`. Run `python -m unittest tests.test_rules_eligibility`: 1 failure (the boundary test). Undo it.
* *D3.2* – in `tools.py` replace `if spec.kind == "write" and not confirmed:` by `if False:`. Run `tests.test_backend`: 1 failure (a write without confirmation is no longer refused). Undo it.
* *D3.3* – in `backend/service.py::submit_application` replace `if not same:` by `if False:`. Run `python -m unittest tests.test_backend`: 1 failure (`test_a_replayed_request_id_with_different_details_is_refused_not_reported_as_a_duplicate`). Undo it.
* *Own contribution (optional)* – cross-check three EMI values and the rate-slab steps (24→25 and 48→49 months) in a spreadsheet (`=ROUND(PMT(rate/12/100, n, -P), 0)`) and add them to `tests/test_emi.py`; the EMI *falls* from ₹27,826 to ₹27,104 when ₹6 lakh goes from 24 to 25 months but *rises* from ₹15,653 to ₹15,697 from 48 to 49 months.

---

## Module 4 — Response generation, interfaces and the scenario harness

**What it does.** `nlg.py` (every wording; figures come in as arguments), the CLI, the HTTP API + web chat UI, and the scenario
runner that turns `scenarios/*.json` into tests, transcripts and the report tables.

**Key functions** – `nlg.quote_text`, `quote_diff`, `validation_error`, `confirm_prompt`, `submit_success`, `suggestions`;
`cli.main`; `server.Router.handle`, `make_handler`; `scenarios.run_scenario`, `render_transcript`; `scripts/run_all.py`.

**Design decisions to explain**
* *Templates only, grounded*: no sentence contains a number the code did not receive – enforced by invariant I4 on every reply.
* *Transport-independent routing*: `Router.handle(method, path, body)` is a pure function, so the API is tested without opening a port; the `http.server` handler is a thin wrapper tested over an in-process socket pair.
* *One scenario file = one test + one transcript + one table row + one demo script*, so the report cannot disagree with the tests.

**Run / show** – `python -m loan_assistant.server` (web UI), the `curl` example from the README, `python scripts/run_all.py`, open `docs/transcripts/UC5.md`; `python -m unittest tests.test_scenarios tests.test_interfaces -v`.

**Challenges that really came up**
1. *No sockets in the development sandbox*, so a real server could not be started: the server was refactored into `Router.handle()` plus a thin wrapper; a real-TCP test exists but skips itself when sockets are blocked.
2. *Environment surprises*: an HTTP proxy answered `localhost` requests with 502 (tests now bypass proxies); a non-UTF-8 terminal could crash on `₹` (stdio is forced to UTF-8 with replacement).
3. *A test suite that never fails proves nothing*: `scripts/mutation_check.py` plants 26 bugs and confirms each is caught (three survivors in the last extension revealed real gaps: no test for a replayed request ID, an untested EMI-proximity rule and a grounding checker that was never shown to fail).

**Drills**
* *D4.1* – in `nlg.py::submit_success` replace `{record['application_id']}` in the `Application ID :` line by `LN-100001`. Run `python -m unittest tests.test_scenarios`: 3 failures (UC5, F1, E9). Undo it.
* *D4.2* – in `server.py::Router._post` delete the `if len(body) > MAX_BODY_BYTES:` check. Run `tests.test_interfaces`: 1 failure (413 test). Undo it.
* *Own contribution (optional)* – add scenario `E11` “submitting twice never creates a second application” (after trying it by hand), then check that it can fail; one JSON file adds a test, a transcript, a report row and a demo script.

---

## Commit hygiene (so the repository supports the contribution matrix)

* Each member uploads the files of the module(s) they own (Member 1: Modules 1 and 2; Member 2: Module 3; Member 3: Module 4) to `main` from their own account, on the GitHub website (*Add file → Upload files*, *Commit directly to the main branch*; the files are disjoint, so nothing conflicts); commit messages start with the module (`nlu: …`).
* Sign in to GitHub with your **own** account when you upload (every upload is recorded under the account that was signed in); never upload for someone else.
* Record in the report's contribution matrix the files/functions you own, links to *your* commits or pull requests, and the video time range in which you present.
* Do not fabricate history: if you did not change a file, do not claim it. Small, real changes (the suggested contribution above, a new test, a clarified docstring) are worth more than a large copy. A member who does the optional extra also writes a short contribution note `docs/contributions/<module>.md` in their own words (what they ran, what they added, one challenge).
