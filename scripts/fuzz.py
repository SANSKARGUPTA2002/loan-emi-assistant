"""Heavy random-conversation fuzzing of the seven safety invariants (I1-I7).

    python scripts/fuzz.py                       # 40 seeds x 60 conversations x 20 turns = 48,000 turns (about 15 s)
    python scripts/fuzz.py --seeds 150 --conversations 80 --steps 30     # 360,000 turns (about 2 min)

The unit tests already replay 400 seeded conversations (`tests/test_invariants.py`); this script is the same walk with
more seeds. It prints the first example of every kind of violation (seed, conversation, step, message, reply) so a
failure can be reproduced with ``random.Random(seed)``. Exit code 0 only if there is no violation and no exception.
"""
import argparse
import collections
import pathlib
import random
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tests.fuzzing import random_conversation  # noqa: E402
from tests.helpers import make_bot  # noqa: E402
from tests.invariants import INVARIANTS, turn_violations  # noqa: E402

FAULTS = [None, None, None, {"submit_application": 1}, {"calculate_emi": 1}, {"lookup_interest_rate": 2}, {"get_application_status": 1}]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--seeds", type=int, default=40, help="number of seeds (0 .. n-1)")
    ap.add_argument("--conversations", type=int, default=60, help="conversations per seed")
    ap.add_argument("--steps", type=int, default=20, help="user turns per conversation")
    args = ap.parse_args(argv)

    turns = writes = 0
    kinds = collections.Counter()
    examples = {}
    for seed in range(args.seeds):
        rng = random.Random(seed)
        for convo in range(args.conversations):
            faults = rng.choice(FAULTS)
            bot = make_bot(faults=faults)  # strict: an internal exception is raised, not hidden
            sid = f"fuzz-{seed}-{convo}"
            for step, text in enumerate(random_conversation(rng, args.steps)):
                before = bot.state(sid)
                try:
                    reply = bot.respond(sid, text)
                except Exception as exc:  # noqa: BLE001 - any crash is a finding
                    kind = f"EXCEPTION {type(exc).__name__}"
                    kinds[kind] += 1
                    examples.setdefault(kind, (seed, convo, step, text[:80], repr(exc)[:200]))
                    break
                turns += 1
                for violation in turn_violations(bot, text, before, reply):
                    kind = violation.split()[0]
                    kinds[kind] += 1
                    examples.setdefault(kind, (seed, convo, step, text[:80], violation[:200], reply.text[:200]))
            writes += bot.service.write_count
            bot.close()

    print(f"{turns:,} turns in {args.seeds * args.conversations:,} conversations ({args.seeds} seeds); "
          f"{writes:,} applications created along the way")
    print("invariants checked on every turn: " + "; ".join(INVARIANTS))
    if not kinds:
        print("no violations, no exceptions")
        return 0
    for kind, count in sorted(kinds.items()):
        print(f"{kind}: {count} x  first at (seed, conversation, step, message, detail) = {examples[kind]}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
