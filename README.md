# Loan EMI & Eligibility Assistant

A task-oriented conversational assistant that collects a user's **monthly income, loan amount and tenure**, computes the
**EMI and eligibility** from sample rules, and **recomputes everything when the user changes the amount or tenure**.
It finishes with a confirmed, verifiable outcome (a mock loan application with an ID) and never states a number or
claims an action that did not come from a real calculation or tool call.

Built for **Conversational AI (S1-26_AIMLCZG521) – Assignment 1, Phase I – Group 151**
(project allocation: *Loan EMI and eligibility assistant*, Banking & Insurance).

> **All data is synthetic.** The rules, the interest-rate card and the "bank" records are invented for a university
> assignment; the bank is an in-process mock service. Nothing here is real lending policy and nothing is sent anywhere.

---

## 1. What it does

| Assignment requirement (§1 "at minimum, the assistant must…") | How it is met | Evidence |
|---|---|---|
| Understand the goal and extract details from free text, including several details in one message | Rule-based NLU: number/money/duration parser + cue-based role assignment (`earn`, `loan`, `a month`, `per annum`, …) | scenario **UC1**; 120-utterance labelled set |
| Track state across turns (“make it 8 lakh instead”) | `SessionState` (slots, open question, quote, pending action) + context-aware NLU | **UC2, UC3, UC4** |
| Ask and validate | Missing slots are asked one at a time; every value is checked against the rule book (`R-AMT-01`, `R-TEN-01`, …) and rejected with the rule that was broken | **UC2, E1** |
| Apply corrections and re-check dependants | A change marks the quote stale; the rate is looked up again only if the tenure changed; EMI and eligibility are recomputed; a before/after diff is shown | **UC3, E5, E7** |
| Act through mock services (≥1 lookup, ≥1 write), confirm before any change, report the real result | 5 read/compute tools + 1 write tool (`submit_application`); the write is refused unless the user confirmed; the application ID shown is the one stored | **UC5, F1** |
| Handle failures: unavailable items, no matching record, ambiguous references, service errors, out-of-scope | Unsupported product, unknown application ID, ambiguous number/range, simulated outages with retry, out-of-scope text | **F1–F7, E2, E3, E8** |
| Close with an actionable outcome and a reviewable summary | Application ID + status, `summary` command, next-step hints | **UC5** |

## 2. Requirements and installation

* **Python 3.9 or newer.** Tested on 3.9.6 and 3.12.7. (If `python` is not found on your machine, use `python3` everywhere below, or type `alias python=python3` once in the terminal window.)
* **No third-party packages are needed to run the assistant** – it uses only the Python standard library
  (`sqlite3`, `http.server`, `decimal`, `re`, `json`, …).
* `pytest` is optional (`pip install -r requirements-dev.txt`); the whole test suite also runs with plain `unittest`.

```bash
git clone <repository-url> loan-emi-assistant
cd loan-emi-assistant
python --version
```

`python --version` must show 3.9 or newer.

## 3. Run it

### Command-line chat (primary interface)

```bash
python -m loan_assistant
```

Add `--trace` (`python -m loan_assistant --trace`) to also show the NLU output, the tool calls and the state for every turn.

Try:

```text
you> I earn 80,000 a month and need a 6 lakh loan for 4 years
you> make it 15 lakh instead
you> what about 6 years?
you> submit
you> yes
you> status LN-100004
```

In-chat commands: `/state` (show the conversation state as JSON) · `/tools` (tool schemas) · `/trace` · `/reset` · `/quit`.
Say `help` for what the assistant understands, `summary` for a recap, `new quote` to start over.

Replay a prepared conversation (one user message per line; `#` starts a comment):

```bash
python -m loan_assistant --script demo/UC3.txt --trace
python -m loan_assistant --script demo/F1.txt --trace --fail submit_application:1
```

The second command simulates an outage of the back end (`--fail submit_application:1`).

`demo/` contains one script for every scenario in `scenarios/` (the five use cases `UC1`–`UC5`, failure cases `F1`–`F7`
and edge cases `E1`–`E10`; `E6` is a 600-character message and has no script).

### Web chat UI and HTTP API

```bash
python -m loan_assistant.server
```

Then open <http://127.0.0.1:8000>.

| Endpoint | Purpose |
|---|---|
| `GET /` | chat page with a live “assistant memory” panel (slots, stage, quote, tool calls) |
| `POST /api/chat` | `{"session_id": "demo", "message": "…"}` → `reply`, `stage`, `state`, `tool_calls`, `suggestions` |
| `POST /api/reset` | `{"session_id": "demo"}` |
| `GET /api/session/<id>` · `GET /api/tools` · `GET /api/health` | state snapshot · tool schemas · liveness |

```bash
curl -s localhost:8000/api/chat -H 'Content-Type: application/json' \
     -d '{"session_id":"demo","message":"I earn 80k a month, need 6 lakh for 4 years"}'
```

### As a Python library

```python
from loan_assistant import LoanAssistant

bot = LoanAssistant()
reply = bot.respond("demo", "I earn 80,000 a month and need a 6 lakh loan for 4 years")
print(reply.text)                 # the quote
print(reply.state["quote"]["emi"])  # 15653
print([t.name for t in reply.tool_trace])   # lookup_interest_rate, calculate_emi, check_eligibility
```

## 4. Tests and evidence

| Command | What it does |
|---|---|
| `python -m unittest discover -s tests -t .` | the unit tests: 199 tests, about 3 s (or: `python -m pytest -q`) |
| `python scripts/run_all.py` | tests + scenarios + evaluation; regenerates everything under `docs/` |
| `python scripts/mutation_check.py` | plants 26 deliberate bugs; every one must be caught (~1.5 min) |
| `python scripts/mutation_check.py --list` | numbered list of the planted bugs; then e.g. `--only 7` or `--only "EMI budget"` runs just those (a few seconds) |
| `python scripts/fuzz.py` | 48,000 random turns through the 7 safety invariants (~15 s); `--seeds`, `--conversations`, `--steps` scale it up |
| `python scripts/sync_counts.py --check` | are the numbers quoted in this README the generated ones? (without `--check` it rewrites them) |

What the evidence files contain (all regenerated by `run_all.py`, none typed by hand):

| File | Content |
|---|---|
| `docs/transcripts/<scenario id>.md` (UC1–UC5, E1–E10, F1–F7) | full conversations with the tool calls the assistant made and per-turn checks |
| `docs/test_results/scenario_results.md` | expected-vs-actual table for the 22 scenarios |
| `docs/test_results/unit_tests.md` / `.json` | every unit test with its outcome and duration |
| `docs/test_results/evaluation_summary.md` / `.json` | slot-extraction P/R/F1, numeric correctness, task success, safety invariants, latency |
| `docs/test_results/mutation_check.md` | the planted-bug check |
| `docs/use_cases.md` | the use-case table (generated from the scenario files) |
| `docs/MODULE_INTERFACES.md` | classes/functions/signatures read from the source with `ast` |

**What is verified, and how**

* **Numbers**: every EMI is compared with an *independent* float implementation (and two textbook values: ₹10,00,000 at 10 % for 10 years = ₹13,215; ₹5,00,000 at 12 % for 5 years = ₹11,122); a month-by-month amortisation must reach a zero balance.
* **No invented data / no phantom actions**: seven invariants (`tests/invariants.py`) are checked on every turn of every scenario *and* on thousands of seeded random conversations, including simulated outages – a write only happens after confirmation, “application created” wording only appears with a real write, and every ₹ amount, percentage and application ID in a reply can be traced to state, a tool result, the rules, what the user typed, or the documented annual→monthly conversion of it (a test tampers with real replies to prove the checker reports an invented figure).
* **The tests can fail**: `scripts/mutation_check.py` flips boundaries, removes validation and the confirmation gate, etc.; all 26 planted bugs are detected (the last eight re-introduce defects found by an independent AI QA review; see `tests/test_regressions.py`).

## 5. Configuration

None is required. Optional settings (command-line flag → environment variable → default); see `.env.example`.
There are **no secrets and no API keys** because the assistant calls no external service.

| Setting | Flag | Variable | Default |
|---|---|---|---|
| mock application database | `--db PATH` | `LOAN_ASSISTANT_DB` | in-memory, re-seeded on every start (so application IDs are reproducible: first new one is `LN-100004`) |
| session snapshots | `--sessions-dir DIR` | `LOAN_ASSISTANT_SESSIONS_DIR` | none |
| simulated outages | `--fail tool:count,…` | `LOAN_ASSISTANT_FAULTS` | none |
| server address | `--host`, `--port` | `LOAN_ASSISTANT_HOST`, `LOAN_ASSISTANT_PORT` | `127.0.0.1:8000` |

## 6. How it is built

```
user ─► interface (cli.py | server.py + web/index.html | Python API)
        └─► assistant.py  LoanAssistant.respond(session_id, text)
              └─► dialogue.py  DialogueManager.handle(state, text)
                    ├─ nlu.py + textnum.py   text → acts, entities, flags
                    ├─ state.py + models.py  conversation memory (slots, open question, quote, pending action)
                    ├─ tools.py              function-calling-style registry; write tools need confirmed=True
                    │    └─ backend/service.py   mock bank: rate lookup, EMI, eligibility, policy search, status, submit
                    │         ├─ rulebook.py · emi.py · eligibility.py   sample rules and maths (Decimal)
                    │         ├─ knowledge.py                             TF-IDF retrieval over the policy sheet
                    │         └─ store.py                                 SQLite applications DB
                    └─ nlg.py                templates only – every figure comes from state or a tool result
```

Diagrams (regenerate with `python docs/diagrams/make_diagrams.py`): `docs/diagrams/architecture.svg`, `components.svg`,
`pipeline.svg`, `data_flow.svg`, `state_machine.svg`. Longer write-up: [`docs/architecture.md`](docs/architecture.md).

**Why a rule-based dialogue manager and not an LLM?** The task is a closed, three-slot domain where money must be exact
and every statement must be traceable. A deterministic pipeline gives exact arithmetic, reproducible tests (no API key,
no sampling, no cost) and explainable behaviour. The tool layer already has the shape of LLM function calling, so a
model-based NLU/planner can be added in Phase II behind the same `parse()` / tool interfaces.

### Sample rules (synthetic – `loan_assistant/data/rules.json`)

| Rule | Meaning |
|---|---|
| `R-AMT-01` | loan amount ₹50,000 – ₹25,00,000 |
| `R-TEN-01` | tenure 12 – 84 months |
| `R-INC-01` | gross monthly income ≥ ₹25,000 |
| `R-FOIR-01` | EMI ≤ 40 % of monthly income |
| `R-RATE-01` | 12–24 months 10.50 % · 25–48 months 11.50 % · 49–84 months 12.50 % p.a. |

EMI = P·r·(1+r)ⁿ ÷ ((1+r)ⁿ − 1), r = annual rate ÷ 12 ÷ 100, rounded half-up to whole rupees.
Other data: `knowledge_base.json` (policy passages the retrieval component cites) and `seed_applications.json`
(three synthetic applications `LN-100001…3` so the status lookup has something to find).

## 7. Repository layout

```
loan_assistant/        the application (standard library only)
  backend/             rule book, EMI maths, eligibility engine, SQLite store, retrieval, mock bank service
  data/                rules.json · knowledge_base.json · seed_applications.json   (all synthetic)
  web/index.html       single-page chat UI
scenarios/             22 scripted conversations (JSON) = single source for tests, transcripts, report tables
tests/                 199 tests (unittest-style, pytest-compatible) · tests/data/nlu_cases.json (labelled utterances)
scripts/               run_all.py · run_scenarios.py · evaluate.py · mutation_check.py · fuzz.py · sync_counts.py · gen_module_docs.py
demo/                  one `--script` file per scenario (except E6, the 600-character message)
docs/                  architecture.md · diagrams/ · transcripts/ · test_results/ · MEMBER_MODULES.md · VIDEO_RUNSHEET.md · …
```

## 8. Reproducibility

| Item | Value |
|---|---|
| Model / quantisation / inference framework / batch size | **none** – rule-based NLU, no learned model |
| Runtime dependencies | none (Python standard library) |
| Randomness | none in the assistant; the fuzz tests and `scripts/fuzz.py` use fixed seeds (`20261130`, `7`, and `0 … n-1`) |
| Clock | injectable; scenario runs use a fixed clock so transcripts are byte-for-byte reproducible |
| Test workload | 199 unit tests · 22 scenarios (466 checks) · 120 labelled utterances · 5,600 random turns · 3,650 EMI + 1,360 verdict grid points |
| Latency method | wall-clock `perf_counter_ns` around `respond()`, in-process, 5 repeated runs over every scenario turn (568 turns per run; `scripts/evaluate.py`) |

## 9. Known limitations (Phase I)

* English only; understands Indian-style amounts (`6 lakh`, `₹5,00,000`, `50k`, `1.2 crore`, `12 LPA`) but not Hinglish
  (`3 saal`), compound amounts (`5 lakh 50 thousand`) or negation (“I don't want 5 lakh, I want 6 lakh”) – these ask or leave
  a slot empty and never guess (checked by the labelled set).
* One product (a personal loan); other products are declined. One income figure per conversation (no joint applicants).
* The interest rate is read from the rate card by tenure only; a user-supplied rate or an EMI budget is declined (the assistant says so and stores nothing).
* A relative change needs a unit and a direction (“extend the tenure by 2 years”, “reduce the loan by 1 lakh”); “by 2” alone is asked about, and a difference to the income (“my salary went up by 10k”) is not applied.
* Prepayment, foreclosure and similar questions are not in the sample policy sheet: the assistant says it did not understand rather than guessing.
* Policy answers come from ten short synthetic passages; unrelated questions get an honest “not covered”.
* The HTTP server uses `http.server` (fine for a demo, not for production); no authentication or rate limiting.
* Rule-based NLU is brittle to unusual phrasing; the labelled set was written by the project team, not an independent annotator, and cases `N090`–`N120` were added *after* an independent review found defects, so they are regression cases, not a held-out test.

## 10. Phase II (planned, **not** implemented here)

LLM-based NLU/planner using the existing tool schemas; agentic multi-step planning (e.g. “find the cheapest eligible
combination”); security hardening (PII masking, prompt-injection and abuse defences, authentication); AgentOps
(tracing, dashboards, regression/evaluation pipelines); governance (audit log, disclosures, human hand-off);
production deployment (container, ASGI server, persistent database).

## 11. Team and contributions

The group has three members and the code base has four technical modules, so Sanskar Gupta owns two of them (Modules 1 and 2).

| Member | BITS ID | Module(s) (see [`docs/MEMBER_MODULES.md`](docs/MEMBER_MODULES.md)) | Main files |
|---|---|---|---|
| Sanskar Gupta | 2025AA05558 | Module 1 – language understanding and its evaluation; Module 2 – dialogue management, state, facade | `textnum.py`, `nlu.py`, `evaluation.py`, `tests/test_nlu.py`; `dialogue.py`, `state.py`, `models.py`, `assistant.py` |
| Vashishtha Jhunjunwala | 2025AA05573 | Module 3 – back-end services, rules, tool layer | `backend/*`, `tools.py`, `tests/test_backend.py` |
| Akanksha Bhalla | 2025AA05221 | Module 4 – responses, interfaces, scenario harness | `nlg.py`, `cli.py`, `server.py`, `scenarios.py` |

Video (Microsoft Stream) and technical report: linked in the Phase I submission · Phase I tag: `assignment-1`

## 12. AI assistance disclosure

The first implementation, tests, scripts, documentation and diagrams in this repository were drafted with the help of
**Claude Code (Anthropic, model `claude-sonnet-5-5`)** under the group's direction, and executed and checked with the
test tooling described above. Sanskar Gupta (Modules 1 and 2), Vashishtha Jhunjunwala (Module 3) and Akanksha Bhalla (Module 4) each
uploaded the files of their own module(s) to this repository from their own GitHub account, ran the tests and demonstrations of their
module(s), and explain and run them in the video. Every member is
responsible for being able to explain, run and defend the module credited to them.

A second, separate AI agent was used as an **independent QA tester**. It was told to drive the assistant through its Python interface the
way many different users would (about 630 conversations, with and without simulated outages), to compute its own expected EMIs and not to
change the repository; it was not prevented from reading the source. It reported 15 defects (consent gate, reset replay, relative
phrasings, EMI budgets, very large numbers, …) and found no arithmetic error. They are listed as DEF-11 … DEF-25 in the report; each was
reproduced, fixed and pinned in `tests/test_regressions.py`. This review was done by an AI agent, not by human testers.
We re-ran the full test suite ourselves, which includes `tests/test_regressions.py` (one test class per defect DEF-11 … DEF-25).

## 13. References

* Bobrow et al. (1977). *GUS, a frame-driven dialog system.* Artificial Intelligence 8(2). – frame/slot-filling dialogue.
* Williams, Raux, Ramachandran, Black (2013). *The Dialog State Tracking Challenge.* SIGDIAL. – dialogue state tracking.
* Jurafsky & Martin. *Speech and Language Processing* (3rd ed. draft), chapter on chatbots and dialogue systems.
* Rastogi et al. (2020). *Towards Scalable Multi-Domain Conversational Agents: The Schema-Guided Dialogue Dataset.* AAAI. – schema-described services / tool-style APIs.
* Python Software Foundation: documentation of `decimal`, `sqlite3`, `http.server`, `unittest`, `ast`.
