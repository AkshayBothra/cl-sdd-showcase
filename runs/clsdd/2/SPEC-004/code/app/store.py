"""SQLite persistence for expenses and their events."""
import json
import sqlite3
import threading
from datetime import datetime, timezone
from decimal import Decimal

from .money import amount_usd


def now_ts() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def within_limit(amount: str, rate: str, limit: str) -> bool:
    """Exact USD amount <= limit (contracts/SPEC-002-delta.md D1); never uses rounded amount_usd."""
    return Decimal(amount) * Decimal(rate) <= Decimal(limit)


class Store:
    _COLS = (
        "id, submitter_id, amount, currency, category, description, status, created_at,"
        " current_approver_id, rejection_reason, approvals_required, approvals"
    )

    def __init__(self, path: str, fx: dict, users: dict, threshold: str = None):
        """users: id -> {"manager_id": str or None, "approval_limit_usd": decimal string}."""
        self._fx = fx
        self._users = users
        self._threshold = threshold  # two_level_threshold_usd (SPEC-004 E1); None = never two-level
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
                assigned_to TEXT,
                reason TEXT,
                at TEXT NOT NULL,
                PRIMARY KEY (expense_id, seq)
            );
            """
        )
        self._db.commit()

    def _expense(self, row) -> dict:
        id_, sub, amount, cur, cat, desc, status, created, approver, reason, req, appr = row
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
            "current_approver_id": approver,
            "rejection_reason": reason,
            "approvals_required": req,
            "approvals": json.loads(appr),
        }

    def chain(self, user_id: str) -> list:
        """Management chain of a user (manager, manager's manager, ...); excludes the user."""
        out, seen = [], {user_id}
        cur = self._users[user_id]["manager_id"]
        while cur is not None and cur not in seen:
            out.append(cur)
            seen.add(cur)
            cur = self._users[cur]["manager_id"]
        return out

    def _can_see(self, row, caller: str) -> bool:
        return row[1] == caller or caller in self.chain(row[1])

    def _row(self, eid: int):
        return self._db.execute(f"SELECT {self._COLS} FROM expenses WHERE id=?", (eid,)).fetchone()

    def _add_event(self, eid, event, actor, frm, to, assigned, reason, ts):
        self._db.execute(
            "INSERT INTO events (expense_id, seq, event, actor_id, from_status, to_status,"
            " assigned_to, reason, at) VALUES (?, (SELECT COALESCE(MAX(seq),0)+1 FROM events"
            " WHERE expense_id=?), ?,?,?,?,?,?,?)",
            (eid, eid, event, actor, frm, to, assigned, reason, ts),
        )

    def create(self, submitter: str, amount: str, currency: str, category: str, description: str) -> dict:
        ts = now_ts()
        mgr = self._users[submitter]["manager_id"]
        req = 1
        if self._threshold is not None and Decimal(amount) * Decimal(self._fx[currency]) >= Decimal(self._threshold):
            req = 2
        with self._lock:
            try:
                cur = self._db.execute(
                    "INSERT INTO expenses (submitter_id, amount, currency, category, description, status,"
                    " created_at, current_approver_id, approvals_required) VALUES (?,?,?,?,?,?,?,?,?)",
                    (submitter, amount, currency, category, description, "pending", ts, mgr, req),
                )
                eid = cur.lastrowid
                self._add_event(eid, "submitted", submitter, None, "pending", mgr, None, ts)
                self._db.commit()
            except Exception:
                self._db.rollback()
                raise
        return self.get(eid, submitter)

    def get(self, eid: int, caller: str):
        with self._lock:
            row = self._row(eid)
            if row is None or not self._can_see(row, caller):
                return None
            return self._expense(row)

    def list(self, caller: str) -> list:
        with self._lock:
            rows = self._db.execute(
                f"SELECT {self._COLS} FROM expenses WHERE submitter_id=? ORDER BY id", (caller,)
            ).fetchall()
        return [self._expense(r) for r in rows]

    def approvals(self, caller: str) -> list:
        with self._lock:
            rows = self._db.execute(
                f"SELECT {self._COLS} FROM expenses WHERE status='pending' AND current_approver_id=?"
                " ORDER BY id",
                (caller,),
            ).fetchall()
        return [self._expense(r) for r in rows]

    def audit(self, eid: int, caller: str):
        with self._lock:
            row = self._row(eid)
            if row is None or not self._can_see(row, caller):
                return None
            rows = self._db.execute(
                "SELECT seq, event, actor_id, from_status, to_status, assigned_to, reason, at"
                " FROM events WHERE expense_id=? ORDER BY seq",
                (eid,),
            ).fetchall()
        keys = ("seq", "event", "actor_id", "from_status", "to_status", "assigned_to", "reason", "at")
        return [dict(zip(keys, r)) for r in rows]

    def act(self, eid: int, caller: str, action: str, parse_reason=None):
        """Approve or reject in the check order of SPEC-002 delta D6 (steps 2-7).

        Returns (expense, None) or (None, (status, code, message, field)).
        parse_reason() is called at step 6 for reject: returns the reason string or (field, message).
        """
        with self._lock:
            row = self._row(eid)
            if row is None or not self._can_see(row, caller):
                return None, (404, "not_found", "expense not found", None)
            if row[1] == caller:
                return None, (403, "forbidden", "cannot act on your own expense", None)
            if row[6] != "pending":
                return None, (409, "invalid_state", "expense is not pending", None)
            if row[8] != caller:
                return None, (403, "forbidden", "caller is not the current approver", None)
            reason = None
            approvals = json.loads(row[11])
            if action == "reject":
                parsed = parse_reason()
                if isinstance(parsed, tuple):
                    return None, (422, "validation_error", parsed[1], parsed[0])
                reason = parsed
                event, status, approver = "rejected", "rejected", None
            else:
                u = self._users[caller]
                if within_limit(row[2], self._fx[row[3]], u["approval_limit_usd"]):
                    if len(approvals) + 1 >= row[10]:
                        event, status, approver = "approved", "approved", None
                    elif u["manager_id"] is None:
                        return None, (403, "forbidden", "no manager to give the second approval", None)
                    else:
                        event, status, approver = "first_approval", "pending", u["manager_id"]
                    approvals.append(caller)
                elif u["manager_id"] is None:
                    return None, (403, "forbidden", "over limit and no manager to escalate to", None)
                else:
                    event, status, approver = "escalated", "pending", u["manager_id"]
            try:
                self._db.execute(
                    "UPDATE expenses SET status=?, current_approver_id=?, rejection_reason=?, approvals=?"
                    " WHERE id=?",
                    (status, approver, reason, json.dumps(approvals), eid),
                )
                self._add_event(eid, event, caller, "pending", status, approver, reason, now_ts())
                self._db.commit()
            except Exception:
                self._db.rollback()
                raise
            return self._expense(self._row(eid)), None
