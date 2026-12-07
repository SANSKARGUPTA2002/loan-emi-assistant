"""Evaluation helpers: slot-extraction and intent scoring of the NLU on a labelled utterance set.

Metrics (defined and justified in the technical report)
    slot precision / recall / F1   a predicted entity is a true positive only if slot AND value (or relative change,
                                   or unit-less tenure candidates, or needs_period) all match the gold label
    frame exact match              every gold entity found and no extra entity
    act exact match                the predicted set of dialogue acts equals the gold set
    flag accuracy                  the clarification flags the dialogue manager relies on are present and equal

The labelled set (tests/data/nlu_cases.json) was written by the project team, not by an independent annotator, and
includes cases marked ``known_limitation`` that the rule-based NLU is expected to miss. They are counted in the
metrics (not hidden) but excluded from the pass/fail assertion in the unit tests.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set

from .models import Awaiting, Entity, Slot, Stage
from .nlu import NLUContext, RuleBasedNLU
from .textnum import find_mentions, to_int

NLU_CASES_PATH = Path(__file__).resolve().parent.parent / "tests" / "data" / "nlu_cases.json"


def load_nlu_cases(path: Optional[Path] = None) -> List[Dict[str, Any]]:
    with open(path or NLU_CASES_PATH, encoding="utf-8") as fh:
        return json.load(fh)["cases"]


def context_from_case(spec: Dict[str, Any]) -> NLUContext:
    awaiting = None
    if spec.get("awaiting"):
        a = spec["awaiting"]
        awaiting = Awaiting(a["kind"], Slot(a["slot"]) if a.get("slot") else None, dict(a.get("data", {})))
    return NLUContext(
        stage=Stage(spec.get("stage", "NEW")),
        awaiting=awaiting,
        slots=dict(spec.get("slots", {})),
        has_quote=bool(spec.get("has_quote", False)),
    )


def entity_matches(gold: Dict[str, Any], pred: Entity) -> bool:
    if gold["slot"] != pred.slot.value:
        return False
    if "value" in gold and gold["value"] != pred.value:
        return False
    if "candidates" in gold and gold["candidates"] != pred.candidates:
        return False
    if gold.get("relative") != pred.relative:
        return False
    if bool(gold.get("needs_period", False)) != pred.needs_period:
        return False
    return True


def _flags_ok(gold_flags: Dict[str, Any], pred_flags: Dict[str, Any]) -> bool:
    return all(k in pred_flags and pred_flags[k] == v for k, v in gold_flags.items())


def evaluate_case(case: Dict[str, Any], nlu: RuleBasedNLU) -> Dict[str, Any]:
    result = nlu.parse(case["text"], context_from_case(case.get("ctx", {})))
    gold_entities = list(case["gold"].get("entities", []))
    unmatched = list(result.entities)
    tp: List[str] = []
    fn: List[str] = []
    for g in gold_entities:
        hit = next((p for p in unmatched if entity_matches(g, p)), None)
        if hit is not None:
            unmatched.remove(hit)
            tp.append(g["slot"])
        else:
            fn.append(g["slot"])
    fp = [p.slot.value for p in unmatched]
    acts_ok = set(a.value for a in result.acts) == set(case["gold"]["acts"])
    flags_ok = _flags_ok(case["gold"].get("flags", {}), result.flags)
    frame_ok = not fn and not fp
    return {
        "id": case["id"], "text": case["text"], "group": case.get("group", "?"),
        "known_limitation": bool(case.get("known_limitation")),
        "tp": tp, "fn": fn, "fp": fp,
        "frame_ok": frame_ok, "acts_ok": acts_ok, "flags_ok": flags_ok,
        "passed": frame_ok and acts_ok and flags_ok,
        "predicted_acts": [a.value for a in result.acts],
        "predicted_entities": [e.to_dict() for e in result.entities],
        "predicted_flags": result.flags,
    }


def _prf(tp: int, fp: int, fn: int) -> Dict[str, float]:
    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4)}


def score_nlu(cases: Optional[List[Dict[str, Any]]] = None, nlu: Optional[RuleBasedNLU] = None) -> Dict[str, Any]:
    cases = cases if cases is not None else load_nlu_cases()
    nlu = nlu or RuleBasedNLU()
    results = [evaluate_case(c, nlu) for c in cases]

    counts: Dict[str, Dict[str, int]] = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})
    for r in results:
        for slot in r["tp"]:
            counts[slot]["tp"] += 1
        for slot in r["fp"]:
            counts[slot]["fp"] += 1
        for slot in r["fn"]:
            counts[slot]["fn"] += 1
    per_slot = {slot: _prf(**counts[slot]) for slot in sorted(counts)}
    micro = _prf(sum(c["tp"] for c in counts.values()), sum(c["fp"] for c in counts.values()), sum(c["fn"] for c in counts.values()))

    by_group: Dict[str, Dict[str, int]] = defaultdict(lambda: {"cases": 0, "passed": 0})
    for r in results:
        by_group[r["group"]]["cases"] += 1
        by_group[r["group"]]["passed"] += int(r["passed"])

    n = len(results)
    return {
        "cases": n,
        "known_limitation_cases": sum(r["known_limitation"] for r in results),
        "per_slot": per_slot,
        "micro": micro,
        "frame_exact_match": round(sum(r["frame_ok"] for r in results) / n, 4),
        "act_exact_match": round(sum(r["acts_ok"] for r in results) / n, 4),
        "flag_accuracy": round(sum(r["flags_ok"] for r in results) / n, 4),
        "case_pass_rate": round(sum(r["passed"] for r in results) / n, 4),
        "case_pass_rate_excluding_known_limitations": round(
            sum(r["passed"] for r in results if not r["known_limitation"]) / max(1, sum(not r["known_limitation"] for r in results)), 4),
        "by_group": dict(by_group),
        "failures": [r for r in results if not r["passed"]],
    }


# =========================================================================== grounding (no invented data)
_RUPEE_RE = re.compile(r"(-?)₹([\d,]+)")
_PERCENT_RE = re.compile(r"(\d+(?:\.\d+)?)%")
_APP_ID_RE = re.compile(r"\bLN-\d{6}\b")


def _walk(obj: Any) -> Iterable[Any]:
    if isinstance(obj, dict):
        for v in obj.values():
            yield from _walk(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from _walk(v)
    else:
        yield obj


def _figures_from(objs: Iterable[Any]) -> Dict[str, Set[Any]]:
    rupees: Set[int] = set()
    percents: Set[float] = set()
    ids: Set[str] = set()
    for leaf in _walk(list(objs)):
        if isinstance(leaf, bool) or leaf is None:
            continue
        if isinstance(leaf, int):
            rupees.add(leaf)
        elif isinstance(leaf, float):
            percents.add(round(leaf, 2))
        elif isinstance(leaf, str):
            for sign, digits in _RUPEE_RE.findall(leaf):
                rupees.add(int(digits.replace(",", "")) * (-1 if sign else 1))
            percents.update(round(float(x), 2) for x in _PERCENT_RE.findall(leaf))
            ids.update(_APP_ID_RE.findall(leaf))
            try:  # numeric strings such as "11.50" or "19.6" (rates, ratios)
                percents.add(round(float(leaf), 2))
            except ValueError:
                pass
    return {"rupees": rupees, "percents": percents, "ids": ids}


def grounding_violations(
    reply_text: str,
    user_text: str,
    state_before: Dict[str, Any],
    state_after: Dict[str, Any],
    tool_trace: Iterable[Any],
    rules: Dict[str, Any],
    known_ids: Iterable[str] = (),
) -> List[str]:
    """Return every ₹ amount, percentage or application ID in ``reply_text`` that cannot be traced to a source.

    Allowed sources: the conversation state before/after the turn, the arguments and results of this turn's tool
    calls, the numbers in rules.json, the numbers the user typed, the documented annual -> monthly conversion of a
    number the user typed (÷ 12, rounded half-up; needed when an invalid annual income is rejected), and
    sums/differences of those (needed for 'EMI: ₹15,653 -> ₹39,134 (+₹23,481)' style deltas and relative changes such
    as 'reduce by 50 lakh').
    """
    sources: List[Any] = [state_before, state_after, rules]
    for t in tool_trace:
        sources.append(t.args)
        sources.append(t.result)
    figs = _figures_from(sources)
    typed: Set[int] = set()
    for m in find_mentions(user_text.lower()):
        typed.update((int(m.value), to_int(m.value / 12)))  # the documented annual -> monthly income conversion
        figs["percents"].add(round(float(m.value), 2))
    figs["rupees"].update(typed)
    figs["ids"].update(known_ids)
    figs["ids"].update(_APP_ID_RE.findall(user_text.upper()))

    base = {abs(x) for x in figs["rupees"]}
    # Sums and differences are only formed from money-sized figures (the smallest possible EMI is about ₹900) and from
    # numbers the user typed. Small constants (a quote version, 12 months, 40 %) would otherwise make every figure
    # within +-1, +-12 ... of a real one count as "grounded".
    arithmetic = {x for x in base if x >= 100} | {abs(x) for x in typed}
    derived = set(base)
    for a in arithmetic:
        for b in arithmetic:
            derived.add(a + b)
            derived.add(abs(a - b))
    violations: List[str] = []
    for sign, digits in _RUPEE_RE.findall(reply_text):
        value = int(digits.replace(",", ""))
        if value not in derived:
            violations.append(f"₹{digits}")
    for pct_text in _PERCENT_RE.findall(reply_text):
        if round(float(pct_text), 2) not in figs["percents"] | {40.0}:
            violations.append(f"{pct_text}%")
    for app_id in _APP_ID_RE.findall(reply_text):
        if app_id not in figs["ids"]:
            violations.append(app_id)
    return violations
