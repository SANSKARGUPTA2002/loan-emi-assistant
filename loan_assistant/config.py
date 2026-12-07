"""Runtime settings: command-line flags override environment variables, which override defaults.

Environment variables (all optional; see .env.example). There are no secrets because the assistant uses no
external API.

    LOAN_ASSISTANT_DB            SQLite file for the mock application store   (default ":memory:" = fresh each start)
    LOAN_ASSISTANT_SESSIONS_DIR  directory for JSON session snapshots          (default: none, memory only)
    LOAN_ASSISTANT_FAULTS        simulated outages, e.g. "submit_application:1" (default: none)
    LOAN_ASSISTANT_HOST / _PORT  HTTP server bind address                      (default 127.0.0.1:8000)
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Optional


@dataclass
class Settings:
    db_path: str = ":memory:"
    sessions_dir: Optional[str] = None
    faults: Dict[str, int] = field(default_factory=dict)
    host: str = "127.0.0.1"
    port: int = 8000


def parse_faults(spec: Optional[str]) -> Dict[str, int]:
    """'submit_application:1,lookup_interest_rate:2' -> {'submit_application': 1, 'lookup_interest_rate': 2}."""
    faults: Dict[str, int] = {}
    for part in (spec or "").split(","):
        part = part.strip()
        if not part:
            continue
        name, _, count = part.partition(":")
        faults[name.strip()] = int(count) if count.strip() else 1
    return faults


def load_env_file(path: str = ".env") -> None:
    """Minimal .env reader: KEY=VALUE lines; existing environment variables win."""
    p = Path(path)
    if not p.is_file():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def settings_from_env() -> Settings:
    load_env_file()
    return Settings(
        db_path=os.environ.get("LOAN_ASSISTANT_DB", ":memory:") or ":memory:",
        sessions_dir=os.environ.get("LOAN_ASSISTANT_SESSIONS_DIR") or None,
        faults=parse_faults(os.environ.get("LOAN_ASSISTANT_FAULTS")),
        host=os.environ.get("LOAN_ASSISTANT_HOST", "127.0.0.1"),
        port=int(os.environ.get("LOAN_ASSISTANT_PORT", "8000")),
    )
