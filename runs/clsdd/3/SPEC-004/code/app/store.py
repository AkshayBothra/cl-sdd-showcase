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
  created_at TEXT NOT NULL,
  current_approver_id TEXT,
  rejection_reason TEXT,
  approvals_required INTEGER NOT NULL DEFAULT 1,
  approvals TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS events (
  expense_id INTEGER NOT NULL REFERENCES expenses(id),
  seq INTEGER NOT NULL,
  event TEXT NOT NULL,
  actor_id TEXT NOT NULL,
  from_status TEXT,
  to_status TEXT NOT NULL,
  at TEXT NOT NULL,
  assigned_to TEXT,
  reason TEXT,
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

    def create_expense(self, submitter, amount, currency, category, description, approver=None,
                       approvals_required=1):
        ts = now()
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                cur = self._db.execute(
                    "INSERT INTO expenses (submitter_id, amount, currency, category,"
                    " description, status, created_at, current_approver_id, approvals_required)"
                    " VALUES (?,?,?,?,?,?,?,?,?)",
                    (submitter, amount, currency, category, description, "pending", ts, approver,
                     approvals_required),
                )
                eid = cur.lastrowid
                self._db.execute(
                    "INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?)",
                    (eid, 1, "submitted", submitter, None, "pending", ts, approver, None),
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
                "SELECT seq, event, actor_id, from_status, to_status, at, assigned_to, reason FROM events"
                " WHERE expense_id=? ORDER BY seq", (eid,)
            ).fetchall()
        return [dict(r) for r in rows]

    def transition(self, eid, actor, event, to_status, new_approver, reason=None,
                   add_approval=False):
        """Atomically apply a pending -> (pending|approved|rejected) change and record
        exactly one event. Returns the updated expense, or None if the expense is no
        longer pending with `actor` as current approver (lost a race)."""
        ts = now()
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                cur = self._db.execute(
                    "UPDATE expenses SET status=?, current_approver_id=?,"
                    " rejection_reason=COALESCE(?, rejection_reason),"
                    " approvals=CASE WHEN ? THEN json_insert(approvals, '$[#]', ?) ELSE approvals END"
                    " WHERE id=? AND status='pending' AND current_approver_id=?",
                    (to_status, new_approver, reason if event == "rejected" else None,
                     1 if add_approval else 0, actor, eid, actor),
                )
                if cur.rowcount != 1:
                    self._db.execute("ROLLBACK")
                    return None
                seq = self._db.execute(
                    "SELECT MAX(seq) FROM events WHERE expense_id=?", (eid,)
                ).fetchone()[0] + 1
                self._db.execute(
                    "INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?)",
                    (eid, seq, event, actor, "pending", to_status, ts, new_approver,
                     reason if event == "rejected" else None),
                )
                self._db.execute("COMMIT")
            except Exception:
                self._db.execute("ROLLBACK")
                raise
            return self._row(self._db.execute("SELECT * FROM expenses WHERE id=?", (eid,)))

    def pending_for(self, approver):
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM expenses WHERE status='pending' AND current_approver_id=?"
                " ORDER BY id", (approver,)
            ).fetchall()
        return [dict(r) for r in rows]
