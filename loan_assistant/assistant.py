"""Public facade: wires rules, mock back-end, tools, NLU, dialogue manager and session store together.

    from loan_assistant import LoanAssistant
    bot = LoanAssistant()
    reply = bot.respond("demo", "I earn 80,000 a month and need 6 lakh for 4 years")
    print(reply.text)
"""
from __future__ import annotations

import threading
from datetime import datetime
from typing import Any, Callable, Dict, Optional

from .backend.knowledge import PolicyKnowledgeBase
from .backend.rulebook import RuleBook
from .backend.service import MockLoanService
from .backend.store import ApplicationStore, default_clock
from .config import Settings
from .dialogue import DialogueManager
from .models import BotReply
from .state import SessionState, SessionStore
from .tools import ToolRegistry

GENERIC_ERROR = ("Sorry — something went wrong on my side while handling that message. "
                 "Your earlier details are safe. Please try again or say “help”.")


class LoanAssistant:
    def __init__(
        self,
        settings: Optional[Settings] = None,
        clock: Callable[[], datetime] = default_clock,
        strict: bool = False,
    ) -> None:
        """``strict=True`` re-raises internal errors (used by the tests); otherwise a safe apology is returned."""
        self.settings = settings or Settings()
        self.strict = strict
        self.rules = RuleBook.load()
        self.knowledge = PolicyKnowledgeBase.load(self.rules)
        self.store = ApplicationStore(self.settings.db_path, clock=clock)
        self.service = MockLoanService(self.rules, self.store, self.knowledge, faults=self.settings.faults)
        self.tools = ToolRegistry(self.service)
        self.dialogue = DialogueManager(self.tools, self.rules)
        self.sessions = SessionStore(self.settings.sessions_dir)
        self._lock = threading.RLock()

    # ------------------------------------------------------------------ conversation
    def respond(self, session_id: str, text: str) -> BotReply:
        with self._lock:
            state = self.sessions.get(session_id)
            before = state.to_dict()  # lets us roll back if this turn fails half-way
            try:
                reply = self.dialogue.handle(state, text)
            except Exception:
                if self.strict:
                    raise
                # never leave the session half-updated or crash the interface: restore the state from before the turn
                state = SessionState.from_dict(before)
                self.sessions.put(state)
                return BotReply(GENERIC_ERROR, state.stage, state.awaiting, [], [], None, state.snapshot())
            self.sessions.save(state)
            return reply

    def reset(self, session_id: str) -> None:
        with self._lock:
            self.sessions.drop(session_id)

    def state(self, session_id: str) -> Dict[str, Any]:
        with self._lock:
            return self.sessions.get(session_id).snapshot()

    # ------------------------------------------------------------------ test / demo helpers
    def inject_fault(self, tool: str, count: int = 1) -> None:
        self.service.inject_fault(tool, count)

    def close(self) -> None:
        self.store.close()
