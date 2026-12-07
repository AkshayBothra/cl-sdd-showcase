"""SQLite persistence for expenses and their audit events."""
import sqlite3
import threading
from datetime import datetime, timezone

_SCHEMA = """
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

MAX_ID = 2**63 - 1


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class Store:
    def __init__(self, path):
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(_SCHEMA)

    @staticmethod
    def _row(cur):
        r = cur.fetchone()
        return dict(r) if r else None

    def create_expense(self, submitter, amount, currency, category, description):
        ts = now()
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                cur = self._db.execute(
                    "INSERT INTO expenses (submitter_id, amount, currency, category,"
                    " description, status, created_at) VALUES (?,?,?,?,?,?,?)",
                    (submitter, amount, currency, category, description, "pending", ts),
                )
                eid = cur.lastrowid
                self._db.execute(
                    "INSERT INTO events VALUES (?,?,?,?,?,?,?)",
                    (eid, 1, "submitted", submitter, None, "pending", ts),
                )
                self._db.execute("COMMIT")
            except Exception:
                self._db.execute("ROLLBACK")
                raise
            return self._row(self._db.execute("SELECT * FROM expenses WHERE id=?", (eid,)))

    def get_expense(self, eid):
        if eid > MAX_ID:
            return None
        with self._lock:
            return self._row(self._db.execute("SELECT * FROM expenses WHERE id=?", (eid,)))

    def list_expenses(self, submitter):
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM expenses WHERE submitter_id=? ORDER BY id", (submitter,)
            ).fetchall()
        return [dict(r) for r in rows]

    def events(self, eid):
        with self._lock:
            rows = self._db.execute(
                "SELECT seq, event, actor_id, from_status, to_status, at FROM events"
                " WHERE expense_id=? ORDER BY seq", (eid,)
            ).fetchall()
        return [dict(r) for r in rows]
