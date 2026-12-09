"""Mutation check: plant one deliberate bug at a time in a throw-away copy of the code and see whether the tests notice.

    python scripts/mutation_check.py                       # all planted bugs, takes about a minute and a half
    python scripts/mutation_check.py --list                # numbered list of the planted bugs
    python scripts/mutation_check.py --only 7              # just bug number 7 (a few seconds)
    python scripts/mutation_check.py --only 18 "confirmation"   # several: numbers, or a piece of the description

Every planted bug (a flipped boundary, a skipped validation, a removed confirmation gate ...) must make at least one test
fail - otherwise the suite has a blind spot. A full run also writes docs/test_results/mutation_check.md; a run with
--only never writes it (a partial result must not replace the complete one). The real source files are never touched:
every bug is planted in a temporary copy that is deleted afterwards.
"""
import argparse
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parent.parent
PY = sys.executable

M = [
    ("EMI limit boundary: <= becomes <", "loan_assistant/backend/eligibility.py", "foir_ok = emi_value <= cap", "foir_ok = emi_value < cap"),
    ("minimum income boundary: >= becomes >", "loan_assistant/backend/eligibility.py", "income_ok = monthly_income >= rb.min_income", "income_ok = monthly_income > rb.min_income"),
    ("amount minimum boundary: < becomes <=", "loan_assistant/backend/rulebook.py", "if value < lo:", "if value <= lo:"),
    ("rate slab boundary off by one", "loan_assistant/backend/rulebook.py", "slab.min_months <= months <= slab.max_months", "slab.min_months <= months < slab.max_months"),
    ("EMI rounding: half-up becomes floor", "loan_assistant/backend/emi.py", "return int(x.quantize(Decimal(1), rounding=ROUND_HALF_UP))", "return int(x.quantize(Decimal(1), rounding=ROUND_FLOOR))"),
    ("total interest computed wrongly", "loan_assistant/backend/emi.py", "return total_payable, total_payable - principal", "return total_payable, total_payable + principal"),
    ("write tool no longer needs confirmation", "loan_assistant/tools.py", 'if spec.kind == "write" and not confirmed:', 'if False:'),
    ("tool argument validation skipped", "loan_assistant/tools.py", "            _validate_args(spec, args)\n", "            pass\n"),
    ("service stops re-checking eligibility on submit", "loan_assistant/backend/service.py", "        if not evaluation.eligible:\n", "        if False:\n"),
    ("unknown application returns a made-up record", "loan_assistant/backend/service.py", '            raise RecordNotFound(f"no application with ID {application_id}")', '            return {"application_id": application_id, "status": "SUBMITTED", "loan_amount": 1, "tenure_months": 12, "annual_rate_pct": "10.50", "emi": 1, "monthly_income": 1, "created_at": "x", "synthetic_seed": False}'),
    ("application IDs skip a number", "loan_assistant/backend/store.py", "COALESCE(MAX(seq), 0) + 1", "COALESCE(MAX(seq), 0) + 2"),
    ("dialogue: ineligible quotes can be submitted", "loan_assistant/dialogue.py", "        if not q.eligible:\n            return [nlg.cannot_submit_ineligible(q), nlg.quote_options(q)]\n", ""),
    ("dialogue: a correction does not mark the quote stale", "loan_assistant/dialogue.py", "        if changed and s.quote is not None:\n            s.quote_stale = True", "        if False:\n            s.quote_stale = True"),
    ("dialogue: values are not validated", "loan_assistant/dialogue.py", "        issue = self.rb.validate_slot(slot, int(value))", "        issue = None"),
    ("dialogue: pending confirmation survives a change", "loan_assistant/dialogue.py", "        if s.stage == Stage.CONFIRMING and wants_change:", "        if False:"),
    ("dialogue: 'yes' writes without a prior confirmation prompt", "loan_assistant/dialogue.py", "        s.stage = Stage.CONFIRMING\n        s.pending_action = {\"type\": \"submit_application\", \"quote_version\": q.version, \"attempts\": 0}\n        s.awaiting = Awaiting(\"confirm_submit\")\n        return [nlg.confirm_prompt(q)]", "        s.stage = Stage.CONFIRMING\n        s.pending_action = {\"type\": \"submit_application\", \"quote_version\": q.version, \"attempts\": 0}\n        s.awaiting = Awaiting(\"confirm_submit\")\n        return self._execute_submit(s)"),
    ("NLU: 'earn' no longer signals income", "loan_assistant/nlu.py", "earn(?:s|ing|ed)?|earnings?|income|salary", "earnings?|income|salary"),
    ("NLG: success message shows the wrong application ID", "loan_assistant/nlg.py", "f\"  • Application ID : {record['application_id']}\\n\"", "f\"  • Application ID : LN-100001\\n\""),
    # --- added after the independent AI QA review: each one re-introduces a defect that review found (DEF-11 ... DEF-25)
    ("dialogue: any sentence containing 'submit' counts as consent", "loan_assistant/dialogue.py", '(Intent.SUBMIT in acts and bool(flags.get("plain_submit")))', "(Intent.SUBMIT in acts)"),
    ("dialogue: a relative decrease is applied as an increase", "loan_assistant/dialogue.py", 'value = current + delta if e.relative == "add" else current - delta', "value = current + delta"),
    ("dialogue: request id ignores the reset epoch", "loan_assistant/dialogue.py", 'f"{s.session_id}:{s.epoch}:{q.version}:{fingerprint}"', 'f"{s.session_id}:{q.version}:{fingerprint}"'),
    ("service: a replayed request id with different details is accepted", "loan_assistant/backend/service.py", "            if not same:", "            if False:"),
    ("NLU: an EMI budget is read as income or amount", "loan_assistant/nlu.py", '        if emi_budget:  # the money mention nearest the word "emi" is a budget, not income/amount', "        if False:"),
    ("dialogue: a custom interest rate is silently ignored", "loan_assistant/dialogue.py", '        if flags.get("rate_override"):\n            blocks.append(nlg.rate_override(self.rb))', '        if False:\n            blocks.append(nlg.rate_override(self.rb))'),
    ("NLG: absurdly large figures are echoed digit by digit", "loan_assistant/nlg.py", "    huge = abs(issue.value) >= HUGE", "    huge = False"),
    ("grounding checker accepts every figure", "loan_assistant/evaluation.py", "        if value not in derived:", "        if False:"),
]

def failed_tests(stderr):
    """Names of the tests that failed, read from the unittest output."""
    return [m.group(1) for m in re.finditer(r"^(?:FAIL|ERROR): (\S+) \(", stderr, re.M)]


def select(numbers_or_text):
    """1-based indexes of the planted bugs named by their number or by a piece of their description."""
    chosen = []
    for item in numbers_or_text:
        if item.isdigit() and 1 <= int(item) <= len(M):
            hits = [int(item)]
        else:
            hits = [i for i, m in enumerate(M, 1) if item.lower() in m[0].lower()]
        if not hits:
            raise SystemExit(f"no planted bug matches {item!r}; run with --list to see them")
        chosen += [h for h in hits if h not in chosen]
    return chosen


ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
ap.add_argument("--list", action="store_true", help="show the numbered planted bugs and exit")
ap.add_argument("--only", nargs="+", metavar="N_OR_TEXT", help="run only these bugs (numbers from --list, or a piece of the description)")
args = ap.parse_args()
if args.list:
    for i, (name, rel, _old, _new) in enumerate(M, 1):
        print(f"{i:2d}  {name}   [{rel}]")
    raise SystemExit(0)
selected = select(args.only) if args.only else list(range(1, len(M) + 1))

ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
results = []
failed = {}
for number in selected:
    name, rel, old, new = M[number - 1]
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="mut_"))
    try:
        dst = tmp / "repo"
        shutil.copytree(REPO, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache"))
        target = dst / rel
        src = target.read_text(encoding="utf-8")
        if old not in src:
            results.append((name, "PATTERN NOT FOUND", ""))
            continue
        target.write_text(src.replace(old, new, 1), encoding="utf-8")
        proc = subprocess.run([PY, "-m", "unittest", "discover", "-s", "tests", "-t", ".", "-q"], cwd=dst, capture_output=True, text=True, env=ENV, timeout=300)
        tail = (proc.stderr.strip().splitlines() or [""])[-1]
        results.append((name, "KILLED" if proc.returncode != 0 else "SURVIVED", tail))
        failed[name] = failed_tests(proc.stderr)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

width = max(len(r[0]) for r in results)
for name, verdict, tail in results:
    print(f"{verdict:9s} {name:{width}s}  {tail}")
    if args.only and failed.get(name):
        print(f"          tests that failed: {', '.join(failed[name])}")
killed = sum(1 for r in results if r[1] == "KILLED")
print(f"\nmutants killed: {killed}/{len(results)}")

if args.only:  # a partial run never overwrites the complete result file
    raise SystemExit(0 if killed == len(results) else 1)

md = ["# Mutation check", "",
      "`python scripts/mutation_check.py` plants one deliberate bug at a time in a temporary copy of the code and runs the full test suite.",
      "A bug is *killed* when at least one test fails.", "", "| # | Planted bug | Result |", "|---|---|---|"]
md += [f"| {i} | {name} | {verdict} |" for i, (name, verdict, _tail) in enumerate(results, 1)]
md += ["", f"**{killed} of {len(results)} planted bugs were detected.**"]
out = REPO / "docs" / "test_results"
out.mkdir(parents=True, exist_ok=True)
(out / "mutation_check.md").write_text("\n".join(md) + "\n", encoding="utf-8")
raise SystemExit(0 if killed == len(results) else 1)
