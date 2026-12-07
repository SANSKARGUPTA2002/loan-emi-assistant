"""Generate the architecture diagrams (SVG) used in the README, docs/architecture.md and the technical report.

    python docs/diagrams/make_diagrams.py

The diagrams are drawn from code (no drawing tool) so they can be regenerated, and every module path shown in a
diagram is checked to exist - the report rubric says the diagram must match the implementation.

Colour = owning technical module of the four-module split (see docs/MEMBER_MODULES.md):
    blue = Module 1 (NLU)   purple = Module 2 (dialogue/state)   green = Module 3 (back-end/tools)   orange = Module 4 (NLG/interfaces)
"""
from __future__ import annotations

import html
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent

C = {
    "m1": ("#e8f0fe", "#3b6fd8"), "m2": ("#f1e8fe", "#7b3fd1"), "m3": ("#e6f6ee", "#1f8f5f"), "m4": ("#fff1e0", "#d9822b"),
    "data": ("#f3f4f6", "#6b7488"), "ext": ("#ffffff", "#1d2433"), "note": ("#fffbe6", "#b59b00"),
}
INK = "#1d2433"
MODULE_FILES_USED: set = set()


class Svg:
    def __init__(self, w: int, h: int, title: str):
        self.w, self.h = w, h
        self.parts = [f'<rect width="{w}" height="{h}" fill="#ffffff"/>']
        self.text(w / 2, 26, title, size=17, weight="bold")

    # ------------------------------------------------------------------ primitives
    def text(self, x, y, s, size=12, weight="normal", anchor="middle", fill=INK, italic=False):
        style = ' font-style="italic"' if italic else ""
        self.parts.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}" fill="{fill}"{style}>{html.escape(s)}</text>')

    def box(self, x, y, w, h, title, lines=(), kind="m1", dashed=False, title_size=13, line_size=11, file=None):
        fill, stroke = C[kind]
        dash = ' stroke-dasharray="6 4"' if dashed else ""
        self.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="9" fill="{fill}" stroke="{stroke}" stroke-width="1.6"{dash}/>')
        n = len(lines)
        block = title_size + 4 + n * (line_size + 3)
        top = y + (h - block) / 2 + title_size
        self.text(x + w / 2, top, title, size=title_size, weight="bold")
        for i, line in enumerate(lines):
            self.text(x + w / 2, top + 6 + (i + 1) * (line_size + 3), line, size=line_size, fill="#33405c")
        if file:
            for f in file if isinstance(file, (list, tuple)) else [file]:
                MODULE_FILES_USED.add(f)

    def band(self, x, y, w, h, label, kind="data"):
        fill, stroke = C[kind]
        self.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="none" stroke="{stroke}" stroke-width="1.2" stroke-dasharray="3 5"/>')
        self.text(x + 12, y + 16, label, size=11, weight="bold", anchor="start", fill=stroke)

    def arrow(self, pts, label="", dashed=False, both=False, label_pos=0.5, dx=0, dy=-6, anchor="middle", color=INK, size=10.5):
        d = "M " + " L ".join(f"{px:.1f} {py:.1f}" for px, py in pts)
        dash = ' stroke-dasharray="5 4"' if dashed else ""
        start = ' marker-start="url(#arr)"' if both else ""
        self.parts.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="1.5"{dash} marker-end="url(#arr)"{start}/>')
        if label:
            # the label sits on the longest segment of the path
            segments = list(zip(pts[:-1], pts[1:]))
            (x1, y1), (x2, y2) = max(segments, key=lambda sg: abs(sg[1][0] - sg[0][0]) + abs(sg[1][1] - sg[0][1]))
            lx, ly = x1 + (x2 - x1) * label_pos, y1 + (y2 - y1) * label_pos
            for i, part in enumerate(label.split("\n")):
                self.text(lx + dx, ly + dy + i * (size + 1), part, size=size, anchor=anchor, fill="#33405c", italic=True)


    def note(self, x, y, w, h, title, lines, kind="note", size=11.5):
        fill, stroke = C[kind]
        self.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="9" fill="{fill}" stroke="{stroke}" stroke-width="1.4"/>')
        self.text(x + 16, y + 24, title, size=13, weight="bold", anchor="start")
        for i, line in enumerate(lines):
            self.text(x + 16, y + 48 + i * (size + 8), line, size=size, anchor="start", fill="#33405c")

    def legend(self, x, y):
        items = [("m1", "Module 1 · NLU"), ("m2", "Module 2 · dialogue + state"), ("m3", "Module 3 · back-end + tools"),
                 ("m4", "Module 4 · NLG + interfaces"), ("data", "data store / file"), ("ext", "external")]
        for i, (k, label) in enumerate(items):
            fill, stroke = C[k]
            xx = x + (i % 3) * 215
            yy = y + (i // 3) * 22
            self.parts.append(f'<rect x="{xx}" y="{yy}" width="16" height="12" rx="3" fill="{fill}" stroke="{stroke}" stroke-width="1.4"/>')
            self.text(xx + 22, yy + 10.5, label, size=11, anchor="start")

    def render(self) -> str:
        defs = ('<defs><marker id="arr" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
                f'<path d="M 0 0 L 10 5 L 0 10 z" fill="{INK}"/></marker></defs>')
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" height="{self.h}" '
                f'font-family="Helvetica, Arial, sans-serif">{defs}{"".join(self.parts)}</svg>')


def save(svg: Svg, name: str):
    (HERE / name).write_text(svg.render(), encoding="utf-8")


# =============================================================================== 1. high-level architecture
def architecture():
    s = Svg(1040, 900, "Figure 1 — High-level architecture of the Loan EMI & Eligibility Assistant")
    s.box(440, 44, 160, 44, "User", ["types a message"], "ext")
    s.band(40, 104, 960, 96, "INTERFACES (Module 4)", "m4")
    s.box(70, 124, 270, 60, "Command-line chat", ["python -m loan_assistant", "cli.py"], "m4", file="cli.py")
    s.box(385, 124, 270, 60, "HTTP API + web chat UI", ["python -m loan_assistant.server", "server.py · web/index.html"], "m4", file="server.py")
    s.box(700, 124, 270, 60, "Python API / tests", ["LoanAssistant().respond(...)", "scenarios.py · tests/"], "m4", file="scenarios.py")
    s.arrow([(520, 88), (520, 124)], "text in / reply out", dx=78, dy=-12)

    s.box(240, 224, 560, 54, "Assistant facade — assistant.py", ["respond(session_id, text) → BotReply · rolls back the turn on an internal error"], "m2", file="assistant.py")
    s.arrow([(205, 184), (205, 205), (430, 205), (430, 224)])
    s.arrow([(520, 184), (520, 224)])
    s.arrow([(835, 184), (835, 205), (610, 205), (610, 224)])

    s.band(40, 296, 960, 178, "CONVERSATION ENGINE", "data")
    s.box(60, 330, 215, 108, "NLU", ["textnum.py: numbers, money,", "durations, ranges", "nlu.py: roles, intents, flags", "→ NLUResult"], "m1", file=["textnum.py", "nlu.py"])
    s.box(305, 322, 250, 124, "Dialogue manager", ["dialogue.py", "guards · confirmation gate", "slot update + validation", "re-check dependants", "closing prompt"], "m2", file="dialogue.py")
    s.box(585, 330, 190, 108, "Conversation state", ["state.py · models.py", "slots, awaiting, quote,", "pending action, history"], "m2", file=["state.py", "models.py"])
    s.box(805, 330, 175, 108, "Response generation", ["nlg.py", "templates only; every", "number comes from state", "or a tool result"], "m4", file="nlg.py")
    s.arrow([(430, 278), (430, 322)], "", both=True)
    s.arrow([(305, 392), (275, 392)], "", both=True)
    s.text(290, 408, "parse", size=10.5, italic=True, fill="#33405c")
    s.arrow([(555, 384), (585, 384)], "", both=True)
    s.arrow([(555, 350), (572, 350), (572, 312), (892, 312), (892, 330)], "", dashed=True)
    s.text(735, 306, "facts for the reply", size=10.5, fill="#33405c", italic=True)

    s.box(210, 498, 620, 54, "Tool layer — tools.py (function-calling style)", ["6 tools with JSON-schema arguments · write tools refused unless confirmed=True · per-turn call trace"], "m3", file="tools.py")
    s.arrow([(430, 446), (430, 498)], "call(name, args, confirmed)", dx=104, dy=-4, both=True)

    s.band(40, 574, 960, 258, "MOCK BANK BACK-END (Module 3) — synthetic data only", "m3")
    s.box(210, 596, 620, 48, "MockLoanService — backend/service.py", ["lookup_interest_rate · calculate_emi · check_eligibility · search_policy · get_application_status · submit_application"], "m3", file="backend/service.py")
    s.arrow([(520, 552), (520, 596)], "", both=True)
    s.box(70, 676, 270, 66, "rulebook.py · emi.py · eligibility.py", ["validation, rate card, EMI maths,", "eligibility rules + alternatives"], "m3", file=["backend/rulebook.py", "backend/emi.py", "backend/eligibility.py"])
    s.box(385, 676, 270, 66, "knowledge.py", ["TF-IDF retrieval over the policy sheet,", "answers carry passage IDs"], "m3", file="backend/knowledge.py")
    s.box(700, 676, 270, 66, "store.py", ["SQLite applications DB", "(the only write target)"], "m3", file="backend/store.py")
    for cx in (205, 520, 835):
        s.arrow([(cx, 644 if cx == 520 else 644), (cx, 676)] if cx == 520 else [(cx, 644 if False else 620), (cx, 676)], "")
    s.box(70, 770, 270, 46, "rules.json", ["limits · eligibility rules · rate card"], "data")
    s.box(385, 770, 270, 46, "knowledge_base.json", ["policy passages with IDs"], "data")
    s.box(700, 770, 270, 46, "seed_applications.json", ["3 synthetic records loaded at start"], "data")
    for cx in (205, 520, 835):
        s.arrow([(cx, 742), (cx, 770)], "", dashed=True)
    s.text(520, 846, "Session snapshots (optional): sessions/<id>.json written by state.py when --sessions-dir is set.", size=11, italic=True, fill="#33405c")
    s.legend(40, 862)
    save(s, "architecture.svg")


# =============================================================================== 2. component diagram
def components():
    s = Svg(1040, 915, "Figure 2 — Component diagram with module interfaces")
    s.box(40, 50, 200, 56, "cli.py", ["main(argv) → exit code"], "m4", file="cli.py")
    s.box(260, 50, 230, 56, "server.py", ["Router.handle(method, path, body)", "→ (status, type, bytes)"], "m4", file="server.py")
    s.box(510, 50, 230, 56, "scenarios.py", ["run_scenario(dict) → ScenarioResult"], "m4", file="scenarios.py")
    s.box(760, 50, 240, 56, "tests/ · scripts/", ["unittest + pytest · run_all.py"], "m4")

    s.box(280, 150, 480, 60, "assistant.LoanAssistant", ["respond(session_id, text) → BotReply · reset() · state() · inject_fault()"], "m2", file="assistant.py")
    s.arrow([(140, 106), (140, 128), (400, 128), (400, 150)])
    s.arrow([(375, 106), (375, 128), (470, 128), (470, 150)])
    s.arrow([(625, 106), (625, 128), (570, 128), (570, 150)])
    s.arrow([(880, 106), (880, 128), (650, 128), (650, 150)])

    s.box(30, 270, 270, 118, "nlu.RuleBasedNLU", ["parse(text, NLUContext) → NLUResult", "acts: Intent[]   entities: Entity[]", "flags: ambiguity, range, rate_question…", "textnum.find_mentions(text)"], "m1", file=["nlu.py", "textnum.py"])
    s.box(335, 262, 370, 134, "dialogue.DialogueManager", ["handle(SessionState, text) → BotReply", "_respond: guards → confirmation gate →", "slot update → other acts → re-check →", "closing prompt", "_build_quote · _begin_submit · _execute_submit"], "m2", file="dialogue.py")
    s.box(740, 270, 270, 118, "state.SessionState / SessionStore", ["get(id) · save() · put() · drop()", "slots · awaiting · quote · pending_action", "to_dict()/from_dict() JSON round trip"], "m2", file="state.py")
    s.arrow([(520, 210), (520, 262)], "handle()", dx=34, dy=0, both=True)
    s.arrow([(335, 330), (300, 330)], "", both=True)
    s.text(317, 320, "parse", size=10.5, italic=True, fill="#33405c")
    s.arrow([(705, 330), (740, 330)], "", both=True)

    s.box(560, 450, 440, 70, "nlg (module of pure functions)", ["quote_text · ask_slot · validation_error · confirm_prompt ·", "submit_success · policy_text · status_text · suggestions"], "m4", file="nlg.py")
    s.arrow([(620, 396), (620, 450)], "text blocks", dx=48, dy=2)

    s.box(30, 450, 500, 76, "tools.ToolRegistry", ["call(name, args, confirmed=False) → ToolResult(ok, data, error_code)", "schemas() → function-calling definitions", "trace: per-turn list of ToolTrace"], "m3", file="tools.py")
    s.arrow([(430, 396), (430, 450)], "call()", dx=30, dy=2, both=True)

    s.box(30, 570, 970, 74, "backend.service.MockLoanService", ["lookup_interest_rate(tenure) · calculate_emi(principal, rate, tenure) · check_eligibility(income, amount, tenure)",
                                                              "search_policy(query) · get_application_status(id) · submit_application(request_id, income, amount, tenure)  [write, idempotent]"], "m3", file="backend/service.py")
    s.arrow([(280, 526), (280, 570)], "6 handlers", dx=44, dy=2, both=True)
    s.box(30, 690, 310, 92, "backend.rulebook.RuleBook", ["validate_slot(slot, value) → ValidationIssue?", "slab_for_tenure(months) → RateSlab", "+ emi.py: emi(), max_principal()", "+ eligibility.py: evaluate()"], "m3", file=["backend/rulebook.py", "backend/emi.py", "backend/eligibility.py"])
    s.box(365, 690, 310, 92, "backend.knowledge.PolicyKnowledgeBase", ["search(query, top_k)", "→ [{id, title, text, score}]", "TF-IDF · synonyms · MIN_SCORE guard"], "m3", file="backend/knowledge.py")
    s.box(700, 690, 300, 92, "backend.store.ApplicationStore", ["create(request_id, …) → record", "get(id) · get_by_request(request_id)", "SQLite; seeded from seed_applications.json"], "m3", file="backend/store.py")
    for cx in (185, 520, 850):
        s.arrow([(cx, 644), (cx, 690)], "", both=True)

    s.box(30, 806, 970, 40, "Shared contracts: models.py (Slot, Stage, Intent, Entity, NLUResult, Quote, ToolTrace, BotReply) · errors.py · formatting.py", [], "m2", file=["models.py", "errors.py", "formatting.py"], title_size=12)
    s.legend(40, 862)
    save(s, "components.svg")


# =============================================================================== 3. user-to-response pipeline
def pipeline():
    s = Svg(1040, 650, "Figure 3 — User-to-response pipeline (one turn)")
    steps = [
        ("1  Input handling", ["strip, empty / >500", "chars check"], "m2", "dialogue.py"),
        ("2  NLU", ["normalise, find numbers,", "assign roles, detect", "intents + flags"], "m1", "nlu.py"),
        ("3  Guards", ["reset · unsupported", "product · out of scope"], "m2", "dialogue.py"),
        ("4  Confirmation", ["yes → write", "no → cancel", "change → withdraw"], "m2", "dialogue.py"),
        ("5  Slot update", ["validate vs rules,", "store old → new,", "log the change"], "m2", "backend/rulebook.py"),
    ]
    steps2 = [
        ("6  Other acts", ["policy → search_policy", "status → lookup", "summary · help"], "m3", "tools.py"),
        ("7  Re-check", ["rate (if tenure changed)", "EMI · eligibility", "via tools"], "m3", "backend/service.py"),
        ("8  Closing", ["quote + diff, confirm", "prompt or next", "question"], "m4", "nlg.py"),
        ("9  Persist", ["state snapshot,", "history, optional", "JSON file"], "m2", "state.py"),
        ("10  Reply", ["text, stage, awaiting,", "suggestions, tool", "trace, state"], "m4", "assistant.py"),
    ]
    x0, w, gap = 28, 178, 22
    s.box(448, 44, 144, 40, "User message", [], "ext", title_size=12)
    for i, (t, lines, k, f) in enumerate(steps):
        x = x0 + i * (w + gap)
        s.box(x, 112, w, 96, t, lines, k, file=f)
        if i:
            s.arrow([(x - gap, 160), (x, 160)])
    s.arrow([(520, 84), (520, 98), (x0 + w / 2, 98), (x0 + w / 2, 112)])
    s.arrow([(x0 + 4 * (w + gap) + w / 2, 208), (x0 + 4 * (w + gap) + w / 2, 236), (x0 + w / 2, 236), (x0 + w / 2, 262)])
    for i, (t, lines, k, f) in enumerate(steps2):
        x = x0 + i * (w + gap)
        s.box(x, 262, w, 96, t, lines, k, file=f)
        if i:
            s.arrow([(x - gap, 310), (x, 310)])
    s.box(448, 396, 144, 40, "Reply to user", [], "ext", title_size=12)
    s.arrow([(x0 + 4 * (w + gap) + w / 2, 358), (x0 + 4 * (w + gap) + w / 2, 376), (520, 376), (520, 396)])
    s.text(520, 470, "Early exits (the turn stops and a reply is built immediately)", size=12.5, weight="bold")
    exits = [("Reset", "step 3"), ("Unsupported product / out of scope", "step 3"), ("“yes” with a pending submit → write", "step 4"),
             ("“no” with a pending submit → cancel", "step 4")]
    for i, (label, where) in enumerate(exits):
        s.text(60 + (i % 2) * 480, 496 + (i // 2) * 22, f"• {label}  ({where})", size=11.5, anchor="start")
    s.text(520, 566, "Every tool call in steps 6–7 is recorded in the turn trace and shown in the transcripts, so each number in a reply can be traced to its source.", size=11.5, italic=True, fill="#33405c")
    s.legend(40, 590)
    save(s, "pipeline.svg")


# =============================================================================== 4. data flow
def dataflow():
    s = Svg(1120, 720, "Figure 4 — Data-flow diagram")
    # --- row 1: User and response generation
    s.box(40, 66, 150, 62, "User", ["utterance in, reply out"], "ext")
    s.box(440, 66, 250, 62, "P4  Response generation", ["nlg.py — text from facts only"], "m4", file="nlg.py")
    s.arrow([(440, 97), (190, 97)], "reply text + suggestions", dy=-8)
    # --- row 2: processes
    s.box(40, 220, 200, 84, "P1  NLU", ["text → acts, entities,", "flags (ambiguity …)"], "m1", file="nlu.py")
    s.box(370, 220, 250, 84, "P2  Dialogue manager", ["decides the next action", "and what to compute"], "m2", file="dialogue.py")
    s.box(790, 220, 290, 84, "P3  Tool layer + mock bank service", ["lookup · compute · write", "tools.py → backend/service.py"], "m3", file=["tools.py", "backend/service.py"])
    s.arrow([(115, 128), (115, 220)], "utterance", dx=8, anchor="start", dy=4)
    s.arrow([(240, 246), (370, 246)], "NLUResult", dy=-8)
    s.arrow([(370, 280), (240, 280)], "NLUContext", dy=16)
    s.arrow([(620, 246), (790, 246)], "tool call {name, args}", dy=-8)
    s.arrow([(790, 280), (620, 280)], "tool result (data / error)", dy=16)
    s.arrow([(495, 220), (495, 128)], "facts: quote, errors, notes", dx=10, anchor="start", dy=4)
    # --- row 3: data stores
    s.box(300, 410, 250, 74, "D1  Session state", ["slots · awaiting · quote", "pending action · history"], "m2", file="state.py")
    s.box(40, 410, 200, 74, "D5  Session files", ["sessions/<id>.json", "(optional persistence)"], "data")
    s.arrow([(495, 304), (495, 360), (425, 360), (425, 410)], "slots, stage, quote", label_pos=0.5, dy=-8, dx=36, both=True)
    s.arrow([(300, 447), (240, 447)], "snapshot", dy=-8, both=True)
    s.box(790, 380, 115, 74, "D2  rules.json", ["limits, rate card,", "eligibility rules"], "data")
    s.box(955, 380, 125, 74, "D3  KB passages", ["knowledge_base.json", "policy text + IDs"], "data", title_size=12.5)
    s.box(790, 520, 290, 80, "D4  Applications DB (SQLite)", ["backend/store.py · seeded from", "seed_applications.json", "written ONLY after the user confirms"], "data", file="backend/store.py")
    s.arrow([(847, 304), (847, 380)], "limits, rates", dx=8, anchor="start", dy=-28)
    s.arrow([(1017, 304), (1017, 380)], "passages", dx=8, anchor="start", dy=-28)
    s.arrow([(930, 304), (930, 520)], "write / read\napplication", dx=8, anchor="start", dy=70, label_pos=0.58)
    s.text(40, 640, "Arrows show data passed between processes and stores. D1 is read and written by P2 on every turn; D4 is written only by the confirmed submit_application tool.", size=11.5, anchor="start", italic=True, fill="#33405c")
    s.legend(40, 662)
    save(s, "data_flow.svg")


# =============================================================================== 5. dialogue state machine
def state_machine():
    s = Svg(1040, 640, "Figure 5 — Dialogue state machine (conversation stages)")
    pos = {"NEW": (40, 130), "COLLECTING": (300, 130), "QUOTED": (560, 130), "CONFIRMING": (820, 130), "SUBMITTED": (820, 330)}
    desc = {"NEW": ["nothing known"], "COLLECTING": ["slots missing,", "one question open"], "QUOTED": ["quote on screen", "(fresh or stale)"],
            "CONFIRMING": ["waiting for yes / no", "to submit"], "SUBMITTED": ["application created"]}
    for name, (x, y) in pos.items():
        s.box(x, y, 150, 74, name, desc[name], "m2", title_size=14, file="models.py")
    s.arrow([(190, 167), (300, 167)], "first slot asked /\npartial details", dy=-24)
    s.arrow([(450, 167), (560, 167)], "3 valid slots\n+ tools OK", dy=-24)
    s.arrow([(710, 150), (820, 150)], "“submit” / “yes”\n+ eligible quote", dy=-34)
    s.arrow([(820, 188), (710, 188)], "“no” / any change", dy=18)
    s.arrow([(895, 204), (895, 330)], "“yes” → write ok", dx=10, anchor="start", dy=0)
    s.arrow([(820, 367), (635, 367), (635, 204)], "change after submit → new quote\n(the old application is kept)", label_pos=0.55, dy=18)
    s.arrow([(115, 130), (115, 92), (635, 92), (635, 130)], "all three details in the first message", label_pos=0.5, dy=-6)
    s.arrow([(860, 130), (860, 100), (930, 100), (930, 130)], "")
    s.text(895, 76, "write fails: stay here,", size=10.5, italic=True, fill="#33405c")
    s.text(895, 89, "user says “retry”", size=10.5, italic=True, fill="#33405c")
    s.note(40, 440, 960, 150, "Transitions that stay in the same stage", [
        "QUOTED → QUOTED          a correction (amount, tenure, income) marks the quote stale, re-checks what depends on it, shows a before/after diff",
        "COLLECTING → COLLECTING    an invalid value is rejected with the broken rule ID and the same question is asked again",
        "any stage → same stage     policy question, status lookup, summary, help, out of scope: answered, then the open question is repeated",
        "CONFIRMING → CONFIRMING   submit_application failed (service outage): nothing saved, the user can say “retry”",
        "any stage → NEW             “new quote” / “start over” clears the slots and the quote (submitted applications are kept)",
    ])
    s.text(520, 620, "Stage is SessionState.stage; the open question is SessionState.awaiting (slot | income_period | confirm_submit).", size=11.5, italic=True, fill="#33405c")
    save(s, "state_machine.svg")


def main() -> int:
    architecture(); components(); pipeline(); dataflow(); state_machine()
    missing = [f for f in sorted(MODULE_FILES_USED) if not (ROOT / "loan_assistant" / f).exists()]
    if missing:
        print("diagram mentions modules that do not exist:", missing)
        return 1
    print(f"wrote 5 diagrams to {HERE}; all {len(MODULE_FILES_USED)} module files named in them exist")
    return 0


if __name__ == "__main__":
    sys.exit(main())
