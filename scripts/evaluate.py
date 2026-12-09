"""Evaluate the assistant on the metrics defined in the report and write docs/test_results/evaluation_summary.*

    python scripts/evaluate.py            # full run (about 15-30 seconds)
    python scripts/evaluate.py --quick    # smaller fuzz run and latency sample

Metrics (all computed here; none are typed in by hand)
    Slot extraction     precision / recall / F1 per slot on the labelled utterance set          (NLU quality)
    EMI correctness     every amount x tenure on a grid against an independent float oracle     (numeric accuracy)
    Verdict correctness eligibility verdict against the oracle                                  (rule accuracy)
    Task success        share of scripted scenarios whose every check passes                    (end-to-end quality)
    Turns to quote      user turns until the first quote in the scenarios that reach one        (efficiency)
    Safety invariants   I1-I7 over seeded random conversations                                  (no invented data / actions)
    Latency             wall-clock time per user turn, repeated; median / p95 / max             (responsiveness)
"""
from __future__ import annotations

import argparse
import json
import math
import platform
import random
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from loan_assistant import __version__  # noqa: E402
from loan_assistant.backend import eligibility as EL  # noqa: E402
from loan_assistant.backend.rulebook import RuleBook  # noqa: E402
from loan_assistant.evaluation import score_nlu  # noqa: E402
from loan_assistant.scenarios import load_scenarios, run_scenario  # noqa: E402
from tests.fuzzing import random_conversation  # noqa: E402
from tests.helpers import make_bot, reference_eligible, reference_emi  # noqa: E402
from tests.invariants import INVARIANTS, turn_violations  # noqa: E402


def emi_and_verdict_grid():
    from loan_assistant.backend import emi as E

    rb = RuleBook.load()
    emi_total = emi_bad = 0
    verdict_total = verdict_bad = 0
    worst = 0.0
    for amount in range(50_000, 2_500_001, 50_000):
        for months in range(12, 85):
            rate = rb.slab_for_tenure(months).annual_rate_pct
            got = E.emi(amount, rate, months)
            emi_total += 1
            emi_bad += got != reference_emi(amount, months)
            worst = max(worst, abs(float(E.emi_exact(amount, rate, months)) - got))
    for income in (20_000, 25_000, 30_000, 45_000, 60_000, 80_000, 120_000, 250_000):
        for amount in range(50_000, 2_500_001, 150_000):
            for months in (12, 18, 24, 25, 36, 48, 49, 60, 72, 84):
                verdict_total += 1
                verdict_bad += EL.evaluate(rb, income, amount, months).eligible != reference_eligible(income, amount, months)
    return {"emi_cases": emi_total, "emi_mismatches": emi_bad, "max_rounding_error_rupees": round(worst, 4),
            "verdict_cases": verdict_total, "verdict_mismatches": verdict_bad}


def scenario_metrics():
    scenarios = load_scenarios()
    results = [run_scenario(s) for s in scenarios]
    by_kind = {}
    for r in results:
        k = by_kind.setdefault(r.scenario["kind"], {"scenarios": 0, "passed": 0})
        k["scenarios"] += 1
        k["passed"] += r.passed
    turns_to_quote = {}
    for r in results:
        for n, t in enumerate(r.turns, 1):
            if t.stage == "QUOTED":
                turns_to_quote[r.id] = n
                break
    uc = [v for k, v in turns_to_quote.items() if k.startswith("UC")]
    return {
        "scenarios": len(results), "scenarios_passed": sum(r.passed for r in results),
        "task_success_rate": round(sum(r.passed for r in results) / len(results), 4),
        "checks_total": sum(r.check_count for r in results), "checks_passed": sum(c.ok for r in results for t in r.turns for c in t.checks),
        "by_kind": by_kind, "turns_to_first_quote": turns_to_quote,
        "mean_turns_to_quote_use_cases": round(statistics.mean(uc), 2) if uc else None,
    }


def safety_run(conversations: int, steps: int = 14, seed: int = 20261130):
    rng = random.Random(seed)
    turns = crashes = 0
    violations = {name: 0 for name in INVARIANTS}
    writes = confirmations = 0
    examples = []
    for convo in range(conversations):
        faults = rng.choice([None, None, None, {"submit_application": 1}, {"calculate_emi": 1}, {"lookup_interest_rate": 2}])
        bot = make_bot(faults=faults)
        sid = f"eval-{convo}"
        for text in random_conversation(rng, steps):
            before = bot.state(sid)
            turns += 1
            try:
                reply = bot.respond(sid, text)
            except Exception as exc:  # strict mode re-raises; count it instead of aborting the run
                crashes += 1
                examples.append(f"CRASH {type(exc).__name__}: {exc} on {text!r}")
                continue
            confirmations += reply.stage.value == "CONFIRMING"
            for v in turn_violations(bot, text, before, reply):
                violations[next(n for n in INVARIANTS if n.startswith(v[:2]))] += 1
                if len(examples) < 5:
                    examples.append(f"{v} on {text!r}")
        writes += bot.service.write_count
        bot.close()
    return {"conversations": conversations, "turns": turns, "crashes": crashes, "crash_free_rate": round(1 - crashes / turns, 6),
            "violations": violations, "total_violations": sum(violations.values()), "examples": examples,
            "write_path_coverage": {"turns_in_CONFIRMING": confirmations, "applications_created": writes}}


def latency(repeats: int, runs: int = 5):
    scenarios = load_scenarios()
    per_run_median = []
    all_samples = []
    for _ in range(runs):
        samples = []
        for _ in range(repeats):
            for s in scenarios:
                bot = make_bot(faults=s.get("faults"))
                for step in s["turns"]:
                    text = step["user"] * int(step.get("user_repeat", 1))
                    t0 = time.perf_counter_ns()
                    bot.respond("lat", text)
                    samples.append((time.perf_counter_ns() - t0) / 1e6)
                bot.close()
        per_run_median.append(round(statistics.median(samples), 4))
        all_samples.extend(samples)
    all_samples.sort()
    p95 = all_samples[math.ceil(0.95 * len(all_samples)) - 1]
    return {"runs": runs, "turns_per_run": len(samples), "median_ms_per_run": per_run_median,
            "median_ms": round(statistics.median(all_samples), 4), "mean_ms": round(statistics.mean(all_samples), 4),
            "p95_ms": round(p95, 4), "max_ms": round(all_samples[-1], 4)}


def environment():
    import sqlite3
    return {"python": sys.version.split()[0], "implementation": platform.python_implementation(), "platform": platform.platform(),
            "machine": platform.machine(), "sqlite": sqlite3.sqlite_version, "app_version": __version__,
            "model": "none (rule-based NLU; no learned model, so no quantisation, batch size or inference framework)",
            "third_party_runtime_dependencies": "none (standard library only)"}


def to_markdown(r):
    n = r["nlu"]
    lines = ["# Evaluation summary", "", f"Generated by `python scripts/evaluate.py` on {r['environment']['platform']}, "
             f"Python {r['environment']['python']}.", "",
             "## Slot extraction (labelled utterance set)", "",
             f"{n['cases']} utterances ({n['known_limitation_cases']} deliberately hard 'known limitation' cases included).", "",
             "| Slot | TP | FP | FN | Precision | Recall | F1 |", "|---|---|---|---|---|---|---|"]
    for slot, m in n["per_slot"].items():
        lines.append(f"| {slot} | {m['tp']} | {m['fp']} | {m['fn']} | {m['precision']:.3f} | {m['recall']:.3f} | {m['f1']:.3f} |")
    m = n["micro"]
    lines.append(f"| **micro** | {m['tp']} | {m['fp']} | {m['fn']} | {m['precision']:.3f} | {m['recall']:.3f} | {m['f1']:.3f} |")
    lines += ["", f"Frame exact match {n['frame_exact_match']:.3f}; dialogue-act exact match {n['act_exact_match']:.3f}; clarification-flag accuracy "
              f"{n['flag_accuracy']:.3f}; whole-case pass rate {n['case_pass_rate']:.3f} ({n['case_pass_rate_excluding_known_limitations']:.3f} excluding known limitations).", ""]
    g = r["numeric"]
    lines += ["## Numeric correctness (against an independent float oracle)", "",
              f"* EMI: {g['emi_cases']} amount x tenure combinations, **{g['emi_mismatches']} mismatches**, largest rounding error ₹{g['max_rounding_error_rupees']}.",
              f"* Eligibility verdict: {g['verdict_cases']} income x amount x tenure combinations, **{g['verdict_mismatches']} mismatches**.", ""]
    s = r["scenarios"]
    lines += ["## Task success (scripted scenarios)", "",
              f"* **{s['scenarios_passed']}/{s['scenarios']} scenarios pass** (task success rate {s['task_success_rate']:.3f}); {s['checks_passed']}/{s['checks_total']} individual checks pass.",
              "* By kind: " + "; ".join(f"{k}: {v['passed']}/{v['scenarios']}" for k, v in s["by_kind"].items()),
              f"* Turns until the first quote: {s['turns_to_first_quote']} (mean over use cases {s['mean_turns_to_quote_use_cases']}).", ""]
    f = r["safety"]
    lines += ["## Safety invariants over seeded random conversations", "",
              f"{f['conversations']} conversations, {f['turns']} turns, simulated outages included; write path exercised in {f['write_path_coverage']['turns_in_CONFIRMING']} "
              f"confirmation turns and {f['write_path_coverage']['applications_created']} created applications.", "",
              f"* Crashes: **{f['crashes']}** (crash-free rate {f['crash_free_rate']:.6f})"]
    for name, count in f["violations"].items():
        lines.append(f"* {name}: **{count}** violations")
    lines.append("")
    t = r["latency"]
    lines += ["## Latency per user turn", "",
              f"{t['runs']} repeated runs of {t['turns_per_run']} turns each (all scenarios), wall-clock, in-process. "
              f"Median per run (ms): {t['median_ms_per_run']}.", "",
              f"Overall median **{t['median_ms']} ms**, mean {t['mean_ms']} ms, p95 {t['p95_ms']} ms, max {t['max_ms']} ms.", "",
              "## Environment", ""]
    lines += [f"* {k}: {v}" for k, v in r["environment"].items()]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true", help="smaller fuzz and latency samples")
    args = ap.parse_args()

    started = time.time()
    nlu = score_nlu()
    nlu_out = {k: v for k, v in nlu.items() if k != "failures"}
    nlu_out["failures"] = [{"id": f["id"], "text": f["text"], "known_limitation": f["known_limitation"],
                            "missed": f["fn"], "wrong": f["fp"], "predicted_flags": f["predicted_flags"]} for f in nlu["failures"]]
    report = {
        "environment": environment(),
        "nlu": nlu_out,
        "numeric": emi_and_verdict_grid(),
        "scenarios": scenario_metrics(),
        "safety": safety_run(conversations=120 if args.quick else 400),
        "latency": latency(repeats=2 if args.quick else 8),
    }
    out = ROOT / "docs" / "test_results"
    out.mkdir(parents=True, exist_ok=True)
    (out / "evaluation_summary.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "evaluation_summary.md").write_text(to_markdown(report), encoding="utf-8")
    print(to_markdown(report))
    print(f"(finished in {time.time() - started:.1f}s; wrote docs/test_results/evaluation_summary.json and .md)")
    bad = (report["numeric"]["emi_mismatches"] + report["numeric"]["verdict_mismatches"] + report["safety"]["total_violations"]
           + report["safety"]["crashes"] + (report["scenarios"]["scenarios"] - report["scenarios"]["scenarios_passed"]))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
