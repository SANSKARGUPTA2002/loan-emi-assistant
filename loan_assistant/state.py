"""Conversation state (short-term memory) and its optional persistence.

``SessionState`` is everything the assistant remembers about one conversation:
the three slots, what it just asked, the latest quote, any pending write
action and the applications created so far. It round-trips through JSON, so a
restarted server can resume a conversation (``SessionStore`` with a directory).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from .models import Awaiting, Quote, Slot, Stage

MAX_HISTORY = 50


@dataclass
class SessionState:
    session_id: str
    stage: Stage = Stage.NEW
    slots: Dict[str, Optional[int]] = field(default_factory=lambda: {s.value: None for s in Slot})
    awaiting: Optional[Awaiting] = None
    quote: Optional[Quote] = None
    quote_stale: bool = False
    quote_version: int = 0
    pending_action: Optional[Dict[str, Any]] = None
    applications: List[str] = field(default_factory=list)
    submitted: Dict[str, str] = field(default_factory=dict)  # quote version -> application ID
    epoch: int = 0  # grows every time the session id is reset, so a fresh conversation never replays an old write
    turn: int = 0
    fallback_count: int = 0
    asked_application_id: bool = False  # the last reply asked 'which application?'
    slot_log: List[Dict[str, Any]] = field(default_factory=list)
    history: List[Dict[str, Any]] = field(default_factory=list)

    # ------------------------------------------------------------------ helpers
    def slots_complete(self) -> bool:
        return all(v is not None for v in self.slots.values())

    def missing_slots(self) -> List[Slot]:
        return [s for s in Slot if self.slots[s.value] is None]

    def log_turn(self, entry: Dict[str, Any]) -> None:
        self.history.append(entry)
        del self.history[:-MAX_HISTORY]

    def snapshot(self) -> Dict[str, Any]:
        """Compact, JSON-friendly view for the UI and the CLI ``/state`` command."""
        return {
            "session_id": self.session_id,
            "stage": self.stage.value,
            "turn": self.turn,
            "slots": dict(self.slots),
            "awaiting": self.awaiting.to_dict() if self.awaiting else None,
            "quote": self.quote.to_dict() if self.quote else None,
            "quote_stale": self.quote_stale,
            "pending_action": dict(self.pending_action) if self.pending_action else None,
            "applications": list(self.applications),
        }

    # ------------------------------------------------------------------ persistence
    def to_dict(self) -> Dict[str, Any]:
        d = self.snapshot()
        d.update({
            "quote_version": self.quote_version,
            "epoch": self.epoch,
            "submitted": dict(self.submitted),
            "fallback_count": self.fallback_count,
            "asked_application_id": self.asked_application_id,
            "slot_log": list(self.slot_log),
            "history": list(self.history),
        })
        return d

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "SessionState":
        s = cls(session_id=d["session_id"])
        s.stage = Stage(d["stage"])
        s.slots = {slot.value: d["slots"].get(slot.value) for slot in Slot}
        s.awaiting = Awaiting.from_dict(d.get("awaiting"))
        s.quote = Quote.from_dict(d.get("quote"))
        s.quote_stale = bool(d.get("quote_stale", False))
        s.quote_version = int(d.get("quote_version", 0))
        s.epoch = int(d.get("epoch", 0))
        s.pending_action = d.get("pending_action")
        s.applications = list(d.get("applications", []))
        s.submitted = dict(d.get("submitted", {}))
        s.turn = int(d.get("turn", 0))
        s.fallback_count = int(d.get("fallback_count", 0))
        s.asked_application_id = bool(d.get("asked_application_id", False))
        s.slot_log = list(d.get("slot_log", []))
        s.history = list(d.get("history", []))
        return s


class SessionStore:
    """In-memory sessions; if ``directory`` is given every change is also written to ``<id>.json``."""

    def __init__(self, directory: Optional[str] = None) -> None:
        self._sessions: Dict[str, SessionState] = {}
        self._epochs: Dict[str, int] = {}  # session id -> epoch its next fresh conversation starts with
        self._dir = Path(directory) if directory else None
        if self._dir:
            self._dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _safe(session_id: str) -> str:
        return re.sub(r"[^A-Za-z0-9_-]", "_", session_id)[:80] or "session"

    def _path(self, session_id: str) -> Optional[Path]:
        return self._dir / f"{self._safe(session_id)}.json" if self._dir else None

    def get(self, session_id: str) -> SessionState:
        if session_id in self._sessions:
            return self._sessions[session_id]
        path = self._path(session_id)
        if path and path.exists():
            with open(path, encoding="utf-8") as fh:
                state = SessionState.from_dict(json.load(fh))
        else:
            state = SessionState(session_id=session_id, epoch=self._epochs.get(session_id, 0))
        self._sessions[session_id] = state
        return state

    def put(self, state: SessionState) -> None:
        """Replace the in-memory state of a session (used to roll back after a failed turn)."""
        self._sessions[state.session_id] = state

    def save(self, state: SessionState) -> None:
        path = self._path(state.session_id)
        if path:
            tmp = path.with_suffix(".tmp")
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(state.to_dict(), fh, ensure_ascii=False, indent=2)
            tmp.replace(path)

    def drop(self, session_id: str) -> None:
        """Forget a conversation ("new conversation"). The next one under this id gets a higher epoch."""
        old = self._sessions.pop(session_id, None)
        path = self._path(session_id)
        epoch = self._epochs.get(session_id, 0)
        if old is not None:
            epoch = max(epoch, old.epoch)
        elif path and path.exists():
            with open(path, encoding="utf-8") as fh:
                epoch = max(epoch, int(json.load(fh).get("epoch", 0)))
        self._epochs[session_id] = epoch + 1
        if path and path.exists():
            path.unlink()
