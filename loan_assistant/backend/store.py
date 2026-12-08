"""Mock application database (SQLite, standard library only).

This is the *write* side of the mock back-end: ``create`` stores a submitted
application and returns its ID; ``get`` is the lookup used by the status tool.
By default the database lives in memory and is re-seeded on every start, so
the same demo script always produces the same application IDs.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from .rulebook import DATA_DIR

_SCHEMA = """
CREATE TABLE IF NOT EXISTS applications (
    seq            INTEGER PRIMARY KEY,
    application_id TEXT UNIQUE NOT NULL,
    request_id     TEXT UNIQUE NOT NULL,
    monthly_income INTEGER NOT NULL,
    loan_amount    INTEGER NOT NULL,
    tenure_months  INTEGER NOT NULL,
    annual_rate_pct TEXT NOT NULL,
    emi            INTEGER NOT NULL,
    status         TEXT NOT NULL,
    created_at     TEXT NOT NULL,
    synthetic_seed INTEGER NOT NULL DEFAULT 0
)
"""

_COLUMNS = (
    "application_id", "request_id", "monthly_income", "loan_amount", "tenure_months",
    "annual_rate_pct", "emi", "status", "created_at", "synthetic_seed",
)


def default_clock() -> datetime:
    return datetime.now().replace(microsecond=0)


class ApplicationStore:
    def __init__(
        self,
        db_path: str = ":memory:",
        seed_path: Optional[Path] = None,
        clock: Callable[[], datetime] = default_clock,
    ) -> None:
        self.db_path = db_path
        self._clock = clock
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute(_SCHEMA)
            self._conn.commit()
            if self.count() == 0:
                self._load_seed(Path(seed_path) if seed_path else DATA_DIR / "seed_applications.json")

    # ------------------------------------------------------------------ seed
    def _load_seed(self, path: Path) -> None:
        with open(path, encoding="utf-8") as fh:
            seeds = json.load(fh)["applications"]
        for s in seeds:
            seq = int(s["application_id"].split("-")[1]) - 100000
            self._conn.execute(
                "INSERT INTO applications (seq, application_id, request_id, monthly_income, loan_amount,"
                " tenure_months, annual_rate_pct, emi, status, created_at, synthetic_seed)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,1)",
                (seq, s["application_id"], s["request_id"], s["monthly_income"], s["loan_amount"],
                 s["tenure_months"], s["annual_rate_pct"], s["emi"], s["status"], s["created_at"]),
            )
        self._conn.commit()

    # ------------------------------------------------------------------ reads
    def count(self) -> int:
        with self._lock:
            return int(self._conn.execute("SELECT COUNT(*) FROM applications").fetchone()[0])

    def _row(self, row: Optional[sqlite3.Row]) -> Optional[Dict[str, Any]]:
        if row is None:
            return None
        out = {k: row[k] for k in _COLUMNS}
        out["synthetic_seed"] = bool(out["synthetic_seed"])
        return out

    def get(self, application_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            cur = self._conn.execute("SELECT * FROM applications WHERE application_id = ?", (application_id,))
            return self._row(cur.fetchone())

    def get_by_request(self, request_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            cur = self._conn.execute("SELECT * FROM applications WHERE request_id = ?", (request_id,))
            return self._row(cur.fetchone())

    # ------------------------------------------------------------------ write
    def create(
        self,
        request_id: str,
        monthly_income: int,
        loan_amount: int,
        tenure_months: int,
        annual_rate_pct: str,
        emi: int,
        status: str = "SUBMITTED",
    ) -> Dict[str, Any]:
        """Insert a new application and return the stored record."""
        with self._lock:
            seq = int(self._conn.execute("SELECT COALESCE(MAX(seq), 0) + 1 FROM applications").fetchone()[0])
            application_id = f"LN-{100000 + seq}"
            self._conn.execute(
                "INSERT INTO applications (seq, application_id, request_id, monthly_income, loan_amount,"
                " tenure_months, annual_rate_pct, emi, status, created_at, synthetic_seed)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,0)",
                (seq, application_id, request_id, monthly_income, loan_amount, tenure_months,
                 annual_rate_pct, emi, status, self._clock().isoformat()),
            )
            self._conn.commit()
            return self.get(application_id)  # type: ignore[return-value]

    def close(self) -> None:
        with self._lock:
            self._conn.close()
