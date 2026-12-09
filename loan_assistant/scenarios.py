"""Scenario runner: replays scripted conversations and checks every turn against expectations.

One scenario file (``scenarios/*.json``) is the single source of truth for a conversation. The same file is used by

* ``tests/test_scenarios.py``   - one unit test per scenario,
* ``scripts/run_scenarios.py``  - writes the Markdown transcripts and the expected-vs-actual table,
* the technical report          - the use-case table is built from the scenario metadata.

Expectation keys inside a turn's ``expect`` object (all optional)
    reply_contains / reply_not_contains : list of substrings
    stage        : "QUOTED" ...                       slots   : {"loan_amount": 600000, "tenure_months": null}
    quote        : subset of the quote dict           tools   : exact ordered list of tool names called this turn
    awaiting     : null | "slot:loan_amount" | "income_period" | "confirm_submit"
    writes       : number of successful write calls so far      applications : list of application IDs so far
    acts_include : intents the NLU must have detected
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from .assistant import LoanAssistant
from .config import Settings

FIXED_TIME = datetime(2026, 11, 30, 10, 0, 0)  # makes created_at (and so every transcript) reproducible
SCENARIO_DIR = Path(__file__).resolve().parent.parent / "scenarios"


@dataclass
class Check:
    name: str
    expected: Any
    actual: Any
    ok: bool


@dataclass
class TurnResult:
    user: str
    reply: str
    stage: str
    tools: List[str]
    tool_lines: List[str]
    checks: List[Check] = field(default_factory=list)
    acts: List[str] = field(default_factory=list)
    elapsed_ms: float = 0.0

    @property
    def passed(self) -> bool:
        return all(c.ok for c in self.checks)


@dataclass
class ScenarioResult:
    scenario: Dict[str, Any]
    turns: List[TurnResult]
    final_state: Dict[str, Any]
    write_count: int

    @property
    def id(self) -> str:
        return self.scenario["id"]

    @property
    def passed(self) -> bool:
        return all(t.passed for t in self.turns)

    @property
    def check_count(self) -> int:
        return sum(len(t.checks) for t in self.turns)

    def actual_outcome(self) -> str:
        s = self.final_state
        q = s.get("quote")
        parts = [f"stage={s['stage']}"]
        filled = {k: v for k, v in s["slots"].items() if v is not None}
        parts.append("slots=" + (", ".join(f"{k}={v}" for k, v in filled.items()) or "none"))
        if q:
            parts.append(f"EMI=₹{q['emi']:,}; rate={q['annual_rate_pct']}%; eligible={q['eligible']}")
        if s.get("applications"):
            parts.append("applications=" + ",".join(s["applications"]))
        parts.append(f"successful writes={self.write_count}")
        return "; ".join(parts)


# --------------------------------------------------------------------------- loading
def natural_key(name: str):
    """'E2' sorts before 'E10' (plain string order would put E10 first)."""
    m = re.match(r"([A-Za-z]+)(\d+)", name)
    return (m.group(1), int(m.group(2)), name) if m else (name, 0, name)


def load_scenarios(directory: Optional[Path] = None) -> List[Dict[str, Any]]:
    directory = Path(directory) if directory else SCENARIO_DIR
    scenarios = []
    for path in sorted(directory.glob("*.json"), key=lambda p: natural_key(p.stem)):
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        data["_file"] = path.name
        scenarios.append(data)
    return scenarios


# --------------------------------------------------------------------------- checking
def _awaiting_label(awaiting: Optional[Dict[str, Any]]) -> Optional[str]:
    if not awaiting:
        return None
    return f"{awaiting['kind']}:{awaiting['slot']}" if awaiting.get("slot") else awaiting["kind"]


def _check_turn(expect: Dict[str, Any], reply, bot: LoanAssistant, session_id: str) -> List[Check]:
    checks: List[Check] = []
    text = reply.text
    state = reply.state
    for needle in expect.get("reply_contains", []):
        checks.append(Check(f"reply contains {needle!r}", needle, "present" if needle in text else "missing", needle in text))
    for needle in expect.get("reply_not_contains", []):
        checks.append(Check(f"reply does not contain {needle!r}", f"not {needle}", "absent" if needle not in text else "PRESENT", needle not in text))
    if "stage" in expect:
        checks.append(Check("stage", expect["stage"], reply.stage.value, expect["stage"] == reply.stage.value))
    for slot, want in expect.get("slots", {}).items():
        got = state["slots"].get(slot)
        checks.append(Check(f"slot {slot}", want, got, want == got))
    if "quote" in expect:
        quote = state.get("quote") or {}
        for key, want in expect["quote"].items():
            got = quote.get(key)
            checks.append(Check(f"quote.{key}", want, got, want == got))
    if "tools" in expect:
        got = [t.name for t in reply.tool_trace]
        checks.append(Check("tool calls (in order)", expect["tools"], got, expect["tools"] == got))
    if "awaiting" in expect:
        got = _awaiting_label(state.get("awaiting"))
        checks.append(Check("awaiting", expect["awaiting"], got, expect["awaiting"] == got))
    if "writes" in expect:
        got = bot.service.write_count
        checks.append(Check("successful write calls so far", expect["writes"], got, expect["writes"] == got))
    if "applications" in expect:
        got = state.get("applications")
        checks.append(Check("applications created", expect["applications"], got, expect["applications"] == got))
    if "acts_include" in expect:
        got = (reply.nlu or {}).get("acts", [])
        missing = [a for a in expect["acts_include"] if a not in got]
        checks.append(Check("NLU acts include", expect["acts_include"], got, not missing))
    return checks


# --------------------------------------------------------------------------- running
def run_scenario(
    scenario: Dict[str, Any],
    assistant_factory: Optional[Callable[[Dict[str, int]], LoanAssistant]] = None,
) -> ScenarioResult:
    faults = scenario.get("faults", {})
    if assistant_factory:
        bot = assistant_factory(faults)
    else:
        bot = LoanAssistant(Settings(faults=dict(faults)), clock=lambda: FIXED_TIME, strict=True)
    session_id = f"scn-{scenario['id'].lower()}"
    turns: List[TurnResult] = []
    try:
        import time

        for step in scenario["turns"]:
            started = time.perf_counter()
            user_text = step["user"] * int(step.get("user_repeat", 1))
            reply = bot.respond(session_id, user_text)
            elapsed = (time.perf_counter() - started) * 1000
            turn = TurnResult(
                user=user_text, reply=reply.text, stage=reply.stage.value,
                tools=[t.name for t in reply.tool_trace], tool_lines=[t.one_line() for t in reply.tool_trace],
                acts=(reply.nlu or {}).get("acts", []), elapsed_ms=elapsed,
            )
            turn.checks = _check_turn(step.get("expect", {}), reply, bot, session_id)
            turns.append(turn)
        return ScenarioResult(scenario, turns, bot.state(session_id), bot.service.write_count)
    finally:
        bot.close()


# --------------------------------------------------------------------------- transcripts
def render_transcript(result: ScenarioResult) -> str:
    sc = result.scenario
    out = [f"# {sc['id']} — {sc['title']}", ""]
    out.append(f"*Type:* {sc.get('kind', 'scenario')}  |  *Result:* {'PASS' if result.passed else 'FAIL'}  |  "
               f"*Checks:* {sum(c.ok for t in result.turns for c in t.checks)}/{result.check_count}")
    if sc.get("faults"):
        out.append(f"*Simulated outage injected:* `{sc['faults']}`")
    out.append("")
    out.append(f"**Goal:** {sc['goal']}")
    out.append("")
    for n, turn in enumerate(result.turns, 1):
        out.append(f"### Turn {n}")
        out.append("")
        shown = turn.user if turn.user.strip() else "(empty message)"
        if len(shown) > 120:
            shown = f"{shown[:60]}… ({len(turn.user)} characters in total)"
        out.append(f"**User:** {shown}")
        out.append("")
        if turn.tool_lines:
            out.append("```text")
            out.extend(f"[tool] {line}" for line in turn.tool_lines)
            out.append("```")
            out.append("")
        out.append(f"**Assistant** *(stage: {turn.stage})*")
        out.append("")
        out.append("```text")
        out.append(turn.reply)
        out.append("```")
        out.append("")
        out.append("Checks: " + ("; ".join(f"{'✔' if c.ok else '✘'} {c.name}" for c in turn.checks) or "none"))
        out.append("")
    out.append(f"**Final state:** {result.actual_outcome()}")
    return "\n".join(out) + "\n"
