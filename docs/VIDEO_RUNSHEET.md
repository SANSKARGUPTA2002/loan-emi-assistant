# Video run-sheet (Microsoft Stream, 12–20 minutes)

Requirements from the brief that this plan satisfies: all three members are identified and each gets an equal share of the demonstration; each member **identifies their GitHub
contribution, explains one design decision, runs their component or a test, and describes one technical challenge they resolved**; the video **shows the
application starting, the repository structure and the five use cases**; slides-only or one-presenter-for-all is not enough.

The group has three members and the code base has four technical modules (see [`MEMBER_MODULES.md`](MEMBER_MODULES.md)): **Member 1 – Sanskar Gupta owns Modules 1 and 2**,
**Member 2 – Vashishtha Jhunjunwala owns Module 3**, **Member 3 – Akanksha Bhalla owns Module 4**.

Target length **16:00** (limit 12–20 min): a shared introduction (1:30), **4:30 per member**, a shared wrap-up (1:00). Each member's segment follows the same
beats: GitHub contribution (their commits) → design decision → run use cases → run tests → a challenge (shown by planting the bug in a throw-away copy with
`python scripts/mutation_check.py --only …`; Member 1 shows one for each of the two modules) → hand-over. Keep credentials and private data off screen (there are none in this project; do not show personal browser tabs).

## Before recording

1. The project at the final tag: the ZIP of the tag (GitHub → *Releases* → `assignment-1` → *Source code (zip)*), unzipped, then `python --version` in a terminal inside it.
2. `python -m unittest discover -s tests -t .` – must say OK (`Ran 199 tests`, as in the README, section 8). Keep the terminal clear and the font large.
3. Open in tabs: the repository on GitHub (each member's commits page: `…/commits/main/?author=<user name>`), the README (sections “Known limitations”, “Reproducibility”, “Phase II”).
4. Everyone rehearses their segment twice with a timer. Say your **name and registration number** at the start of your segment.
5. Recording: one Webex or Microsoft Teams meeting (recorded; each member shares **their own screen** for their segment) or any screen recorder with voice; the recording is then uploaded to Microsoft Stream.

## Timeline

| Time | Who | What to show and say | Commands |
|---|---|---|---|
| 0:00–1:30 | **All three** (Member 1 drives the screen; each member speaks only their own lines) | Introductions with name and registration number, the allocated project, the repository structure on GitHub, the tag and the passing test suite, **the application starting** | the GitHub *Releases* page (tag `assignment-1`) · `python -m unittest discover -s tests -t .` · `python -m loan_assistant` · `/quit` |
| 1:30–6:00 | **Member 1 – Sanskar Gupta: Module 1 (NLU) and Module 2 (dialogue/state)** | His commits on GitHub for both modules; Module 1 design decision *how a number gets its meaning (cue windows, never guess)* with **UC1** and `--trace` (the `[nlu ]` line is Module 1's output); Module 2 **UC2** (guided questions, validation) and **UC3** (corrections; the rate is looked up again only when the tenure changes — design decision *dependency-aware recompute*); the 61 tests of Modules 1 and 2 and the slot precision/recall on the 120 labelled utterances; two challenges, each shown with the mutation check: *an EMI figure silently stored as income* (Module 1) and *a refusal containing “submit” created an application* (Module 2) | `--script demo/UC1.txt --trace` · `--script demo/UC2.txt --trace` · `--script demo/UC3.txt --trace` · `python -m unittest tests.test_nlu tests.test_textnum tests.test_state tests.test_invariants` · `evaluation.score_nlu` on the labelled set · `python scripts/mutation_check.py --only "EMI budget"` · `python scripts/mutation_check.py --only "any sentence"` |
| 6:00–10:30 | **Member 2 – Vashishtha Jhunjunwala: Module 3 (back-end/tools)** | Commits; **UC4** (cited rules, rate lookup, state preserved) and **UC5** (confirm → write → status); design decision *the tool registry: confirmation gate for the one write tool, typed errors, every call in the trace*; failures **F1** (outage, honest message, safe retry) and **F2** (unknown application ID); the 48 back-end tests and the rate-slab finding (EMI is not monotonic in the tenure); challenge *an EMI exactly at the 40 % limit must be eligible* | `--script demo/UC4.txt --trace` · `--script demo/UC5.txt --trace` · `--script demo/F1.txt --trace --fail submit_application:1` · `--script demo/F2.txt --trace` · `python -m unittest tests.test_emi tests.test_rules_eligibility tests.test_backend tests.test_knowledge` · `python scripts/mutation_check.py --only 1` |
| 10:30–15:00 | **Member 3 – Akanksha Bhalla: Module 4 (responses/interfaces/harness)** | Commits; the **web UI** and its memory panel; `python scripts/run_all.py` (every scenario passes); **F7** (ineligible applicant: the wording and the refused submission); design decision *scenario files as single source of truth / a router that is a pure function*; the 90 tests of the module; challenge *a test suite that never fails proves nothing* | `python -m loan_assistant.server` · `python scripts/run_all.py` · `--script demo/F7.txt --trace` · `python -m unittest tests.test_scenarios tests.test_interfaces tests.test_regressions` · `python scripts/mutation_check.py --only 18` |
| 15:00–16:00 | **All three** | Limitations (English only, rule-based NLU, one product, mock data), Phase II (LLM understanding, planning, security, AgentOps), where the report / GitHub tag / Stream links are | README sections 9 and 10 |

The five use cases appear as **UC1, UC2 and UC3** (Member 1) and **UC4 and UC5** (Member 2). Failure and edge handling: F1 and F2 (Member 2), F7 and the
whole scenario table (Member 3). (`--script …` stands for `python -m loan_assistant --script …`.)

## After recording

1. Upload to **Microsoft Stream**, set sharing so faculty (institutional accounts) can open it, **play it back in a private window / as someone else** to test access, and copy the link.
2. Fill in the contribution matrix (one row per student) with the **actual** time ranges (mm:ss–mm:ss from the player), for example:

| Member | Reg. No. | Technical contribution | Video timestamp | Demonstrated component | Repository evidence |
|---|---|---|---|---|---|
| Member 1 – Sanskar Gupta | 2025AA05558 | Modules 1 and 2 – NLU; dialogue/state | [01:30–06:00] | UC1, UC2, UC3, tests of Modules 1 and 2, slot P/R/F1, two mutation checks | [commit links] |
| Member 2 – Vashishtha Jhunjunwala | 2025AA05573 | Module 3 – back-end/tools | [06:00–10:30] | UC4, UC5, F1, F2, EMI tests, rate-slab finding | [commit links] |
| Member 3 – Akanksha Bhalla | 2025AA05221 | Module 4 – responses/interfaces | [10:30–15:00] | web UI/API, `run_all.py`, F7, scenario and interface tests | [commit links] |

3. The report, the repository commits and the video must agree – re-check each member's row against all three.
