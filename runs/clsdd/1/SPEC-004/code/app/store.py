"""SQLite persistence for expenses and their events."""
import json
import sqlite3
import threading
from datetime import datetime, timezone

_COLS = ("id, submitter_id, amount, currency, amount_usd, category, "
         "description_json, status, created_at, current_approver_id, rejection_reason, "
         "approvals_required, approvals_json")


def now_ts():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _expense(row):
    return {
        "id": row[0], "submitter_id": row[1], "amount": row[2], "currency": row[3],
        "amount_usd": row[4], "category": row[5], "description": json.loads(row[6]),
        "status": row[7], "created_at": row[8],
        "current_approver_id": row[9], "rejection_reason": row[10],
        "approvals_required": row[11], "approvals": json.loads(row[12]),
    }


class Store:
    def __init__(self, path):
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.executescript(
            """
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                submitter_id TEXT NOT NULL,
                amount TEXT NOT NULL,
                currency TEXT NOT NULL,
                amount_usd TEXT NOT NULL,
                category TEXT NOT NULL,
                description_json TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                current_approver_id TEXT,
                rejection_reason TEXT,
                approvals_required INTEGER NOT NULL DEFAULT 1,
                approvals_json TEXT NOT NULL DEFAULT '[]'
            );
            CREATE TABLE IF NOT EXISTS events (
                expense_id INTEGER NOT NULL,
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
        )

    def _get(self, eid):
        r = self._db.execute(
            f"SELECT {_COLS} FROM expenses WHERE id=?", (eid,)).fetchone()
        return _expense(r) if r else None

    def create(self, submitter, amount, currency, usd, category, description,
               approver=None, required=1):
        ts = now_ts()
        with self._lock:
            self._db.execute("BEGIN")
            try:
                cur = self._db.execute(
                    "INSERT INTO expenses (submitter_id, amount, currency, amount_usd, category,"
                    " description_json, status, created_at, current_approver_id,"
                    " approvals_required) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (submitter, amount, currency, usd, category, json.dumps(description),
                     "pending", ts, approver, required))
                eid = cur.lastrowid
                self._db.execute(
                    "INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?)",
                    (eid, 1, "submitted", submitter, None, "pending", ts, approver, None))
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            return self._get(eid)

    def get(self, eid):
        with self._lock:
            return self._get(eid)

    def list_for(self, user):
        with self._lock:
            rows = self._db.execute(
                f"SELECT {_COLS} FROM expenses WHERE submitter_id=? ORDER BY id",
                (user,)).fetchall()
        return [_expense(r) for r in rows]

    def events(self, eid):
        with self._lock:
            rows = self._db.execute(
                "SELECT seq, event, actor_id, from_status, to_status, at, assigned_to,"
                " reason FROM events WHERE expense_id=? ORDER BY seq", (eid,)).fetchall()
        keys = ("seq", "event", "actor_id", "from_status", "to_status", "at",
                "assigned_to", "reason")
        return [dict(zip(keys, r)) for r in rows]

    def pending_for(self, user):
        with self._lock:
            rows = self._db.execute(
                f"SELECT {_COLS} FROM expenses WHERE status='pending'"
                " AND current_approver_id=? ORDER BY id", (user,)).fetchall()
        return [_expense(r) for r in rows]

    def transition(self, eid, actor, event, status, approver, reason=None,
                   approved_by=None):
        """Atomically change state and append exactly one event."""
        ts = now_ts()
        with self._lock:
            self._db.execute("BEGIN")
            try:
                old = self._db.execute(
                    "SELECT status FROM expenses WHERE id=?", (eid,)).fetchone()[0]
                seq = self._db.execute(
                    "SELECT MAX(seq) FROM events WHERE expense_id=?", (eid,)).fetchone()[0] + 1
                self._db.execute(
                    "UPDATE expenses SET status=?, current_approver_id=?, rejection_reason=?"
                    " WHERE id=?", (status, approver, reason, eid))
                if approved_by is not None:
                    prev = json.loads(self._db.execute(
                        "SELECT approvals_json FROM expenses WHERE id=?",
                        (eid,)).fetchone()[0])
                    self._db.execute(
                        "UPDATE expenses SET approvals_json=? WHERE id=?",
                        (json.dumps(prev + [approved_by]), eid))
                self._db.execute(
                    "INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?)",
                    (eid, seq, event, actor, old, status, ts, approver, reason))
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            return self._get(eid)
