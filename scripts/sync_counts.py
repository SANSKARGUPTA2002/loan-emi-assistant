"""Keep the hand-written numbers in README.md equal to the evidence that scripts/run_all.py generates.

    python scripts/sync_counts.py            # rewrite README.md wherever a number is stale
    python scripts/sync_counts.py --check    # only report; exit code 1 if something is stale

The README quotes how many tests, scenarios, checks and labelled utterances there are. Those numbers change whenever a test, a scenario or a
labelled case is added, so they are read from docs/test_results/unit_tests.json and docs/test_results/evaluation_summary.json (written by
`python scripts/run_all.py`) and from the scenario files, never typed from memory.
"""
import argparse
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from loan_assistant.scenarios import natural_key  # noqa: E402


def facts():
    results = ROOT / "docs" / "test_results"
    unit = json.loads((results / "unit_tests.json").read_text(encoding="utf-8"))["summary"]
    evaluation = json.loads((results / "evaluation_summary.json").read_text(encoding="utf-8"))
    edge_ids = [p.stem.split("_")[0] for p in (ROOT / "scenarios").glob("E*.json")]
    return {
        "tests": unit["total"],
        "scenarios": evaluation["scenarios"]["scenarios"],
        "checks": evaluation["scenarios"]["checks_total"],
        "labelled": evaluation["nlu"]["cases"],
        "turns": evaluation["latency"]["turns_per_run"],
        "last_edge": max(edge_ids, key=natural_key)[1:],
    }


def rules(f):
    """(description, pattern, replacement) - the groups that hold a number are rewritten, the words around them are kept."""
    return [
        ("labelled set size in the requirements table", r"\d+(-utterance labelled set)", rf"{f['labelled']}\1"),
        ("test count in the run instructions", r"(the unit tests: )\d+( tests, about 3 s)", rf"\g<1>{f['tests']}\2"),
        ("scenario count in the evidence table", r"(expected-vs-actual table for the )\d+( scenarios)", rf"\g<1>{f['scenarios']}\2"),
        ("scenario count in the repository layout", r"\d+( scripted conversations)", rf"{f['scenarios']}\1"),
        ("test count in the repository layout", r"(tests/\s+)\d+( tests \(unittest-style)", rf"\g<1>{f['tests']}\2"),
        ("test workload row", r"\d+( unit tests · )\d+( scenarios \()\d+( checks\) · )\d+( labelled utterances)",
         rf"{f['tests']}\g<1>{f['scenarios']}\g<2>{f['checks']}\g<3>{f['labelled']}\4"),
        ("turns per latency run", r"(\()\d+( turns per run;)", rf"\g<1>{f['turns']}\2"),
        ("last edge-case id", r"(edge cases `E1`–`E)\d+(`)", rf"\g<1>{f['last_edge']}\2"),
    ]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="only report stale numbers (exit code 1 if any)")
    args = ap.parse_args(argv)

    f = facts()
    readme = ROOT / "README.md"
    text = readme.read_text(encoding="utf-8")
    stale = 0
    for description, pattern, replacement in rules(f):
        matches = list(re.finditer(pattern, text))
        if not matches:
            print(f"  ?  no place found for: {description}  (the README wording changed - update scripts/sync_counts.py)")
            stale += 1
            continue
        new_text = re.sub(pattern, replacement, text)
        if new_text != text:
            print(f"  {'stale' if args.check else 'fixed'}  {description}")
            stale += 1
            text = new_text
    print("generated facts: " + ", ".join(f"{k}={v}" for k, v in f.items()))
    if args.check:
        print("README.md is up to date." if not stale else f"{stale} item(s) need attention (run without --check to fix).")
        return 1 if stale else 0
    if stale:
        readme.write_text(text, encoding="utf-8")
        print("README.md rewritten.")
    else:
        print("README.md already matches the generated evidence.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
