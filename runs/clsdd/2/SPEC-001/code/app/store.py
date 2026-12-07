"""SQLite persistence for expenses and their events."""
import sqlite3
import threading
from datetime import datetime, timezone

from .money import amount_usd


def now_ts() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class Store:
    _COLS = "id, submitter_id, amount, currency, category, description, status, created_at"

    def __init__(self, path: str, fx: dict):
        self._fx = fx
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.executescript(
            """
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                submitter_id TEXT NOT NULL,
                amount TEXT NOT NULL,
                currency TEXT NOT NULL,
                category TEXT NOT NULL,
                description TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS events (
                expense_id INTEGER NOT NULL REFERENCES expenses(id),
                seq INTEGER NOT NULL,
                event TEXT NOT NULL,
                actor_id TEXT NOT NULL,
                from_status TEXT,
                to_status TEXT NOT NULL,
                at TEXT NOT NULL,
                PRIMARY KEY (expense_id, seq)
            );
            """
        )
        self._db.commit()

    def _expense(self, row) -> dict:
        id_, sub, amount, cur, cat, desc, status, created = row
        return {
            "id": id_,
            "submitter_id": sub,
            "amount": amount,
            "currency": cur,
            "amount_usd": amount_usd(amount, self._fx[cur]),
            "category": cat,
            "description": desc,
            "status": status,
            "created_at": created,
        }

    def create(self, submitter: str, amount: str, currency: str, category: str, description: str) -> dict:
        ts = now_ts()
        with self._lock:
            try:
                cur = self._db.execute(
                    "INSERT INTO expenses (submitter_id, amount, currency, category, description, status, created_at)"
                    " VALUES (?,?,?,?,?,?,?)",
                    (submitter, amount, currency, category, description, "pending", ts),
                )
                eid = cur.lastrowid
                self._db.execute(
                    "INSERT INTO events (expense_id, seq, event, actor_id, from_status, to_status, at)"
                    " VALUES (?,?,?,?,?,?,?)",
                    (eid, 1, "submitted", submitter, None, "pending", ts),
                )
                self._db.commit()
            except Exception:
                self._db.rollback()
                raise
        return self.get(eid, submitter)

    def get(self, eid: int, caller: str):
        with self._lock:
            row = self._db.execute(
                f"SELECT {self._COLS} FROM expenses WHERE id=? AND submitter_id=?", (eid, caller)
            ).fetchone()
        return self._expense(row) if row else None

    def list(self, caller: str) -> list:
        with self._lock:
            rows = self._db.execute(
                f"SELECT {self._COLS} FROM expenses WHERE submitter_id=? ORDER BY id", (caller,)
            ).fetchall()
        return [self._expense(r) for r in rows]

    def audit(self, eid: int, caller: str):
        if self.get(eid, caller) is None:
            return None
        with self._lock:
            rows = self._db.execute(
                "SELECT seq, event, actor_id, from_status, to_status, at FROM events"
                " WHERE expense_id=? ORDER BY seq",
                (eid,),
            ).fetchall()
        keys = ("seq", "event", "actor_id", "from_status", "to_status", "at")
        return [dict(zip(keys, r)) for r in rows]
