"""Command-line chat interface.

    python -m loan_assistant                      # interactive chat
    python -m loan_assistant --trace              # also show NLU result + tool calls for every turn
    python -m loan_assistant --fail submit_application:1   # simulate an outage to demo failure handling
    printf 'hi\\n...' | python -m loan_assistant   # piped input is echoed, so output reads like a transcript

In-chat commands: /state  /tools  /trace  /reset  /help  /quit
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import List, Optional

from .assistant import LoanAssistant
from .config import Settings, parse_faults, settings_from_env
from .models import BotReply

BANNER = (
    "=" * 72 + "\n"
    " Loan EMI & Eligibility Assistant  -  Sample Personal Loan (SYNTHETIC data, MOCK services)\n"
    " Conversational AI, Assignment 1 (Phase I), Group 151\n"
    " Try: I earn 80,000 a month and need a 6 lakh loan for 4 years\n"
    " Commands: /state  /tools  /trace  /reset  /help  /quit\n" + "=" * 72
)


def _print_reply(reply: BotReply, trace: bool) -> None:
    if trace and reply.nlu:
        acts = ", ".join(reply.nlu["acts"])
        ents = ", ".join(
            f"{e['slot']}={e['value'] if e['value'] is not None else e['candidates']}"
            f"{'(' + e['relative'] + ')' if e['relative'] else ''}" for e in reply.nlu["entities"]
        ) or "-"
        flags = ", ".join(f"{k}={v}" for k, v in reply.nlu["flags"].items()) or "-"
        print(f"  [nlu ] acts=[{acts}] entities=[{ents}] flags=[{flags}]")
    if trace:
        for call in reply.tool_trace:
            print(f"  [tool] {call.one_line()}")
    lines = reply.text.splitlines() or [""]
    print("bot> " + lines[0])
    for line in lines[1:]:
        print(("     " + line) if line else "")
    if trace:
        print(f"  [state] stage={reply.stage.value} slots={reply.state['slots']} "
              f"awaiting={reply.awaiting.to_dict() if reply.awaiting else None}")
    print()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m loan_assistant", description=__doc__.split("\n")[0])
    p.add_argument("--trace", action="store_true", help="show NLU output, tool calls and state each turn")
    p.add_argument("--db", help="SQLite file for the mock application store (default: in-memory, re-seeded each start)")
    p.add_argument("--sessions-dir", help="directory for JSON session snapshots (default: memory only)")
    p.add_argument("--fail", help="simulate outages, e.g. submit_application:1,lookup_interest_rate:2")
    p.add_argument("--session", default="cli", help="session id (default: cli)")
    p.add_argument("--script", help="read user messages from a text file (one per line, '#' starts a comment) instead of the keyboard")
    p.add_argument("--no-banner", action="store_true")
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    for stream in (sys.stdin, sys.stdout, sys.stderr):  # the ₹ symbol must not crash a non-UTF-8 terminal
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    settings: Settings = settings_from_env()
    if args.db:
        settings.db_path = args.db
    if args.sessions_dir:
        settings.sessions_dir = args.sessions_dir
    if args.fail:
        settings.faults = parse_faults(args.fail)

    bot = LoanAssistant(settings)
    trace = args.trace
    if not args.no_banner:
        print(BANNER)
    scripted = args.script is not None
    source = open(args.script, encoding="utf-8") if scripted else None
    interactive = sys.stdin.isatty() and not scripted
    echo = not interactive  # when input is not typed live, echo it so the output reads as a transcript

    try:
        while True:
            try:
                if scripted:
                    line = source.readline()  # type: ignore[union-attr]
                    if line == "":
                        break
                elif interactive:
                    line = input("you> ")
                else:
                    line = sys.stdin.readline()
                    if line == "":
                        break
            except (EOFError, KeyboardInterrupt):
                print()
                break
            text = line.strip()
            if not text or (text.startswith("#") and echo):  # blank lines; '#' comments in script / piped input
                continue
            if echo:
                print(f"you> {text}")
            if text.startswith("/"):
                cmd = text.lower()
                if cmd in ("/quit", "/exit", "/q"):
                    break
                if cmd == "/state":
                    print(json.dumps(bot.state(args.session), indent=2, ensure_ascii=False))
                elif cmd == "/tools":
                    print(json.dumps(bot.tools.schemas(), indent=2, ensure_ascii=False))
                elif cmd == "/trace":
                    trace = not trace
                    print(f"trace {'on' if trace else 'off'}")
                elif cmd == "/reset":
                    bot.reset(args.session)
                    print("session cleared")
                else:
                    print("commands: /state /tools /trace /reset /quit")
                print()
                continue
            _print_reply(bot.respond(args.session, text), trace)
    finally:
        if source:
            source.close()
        bot.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
