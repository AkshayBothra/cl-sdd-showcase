import json
import re
import sqlite3
import threading
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP

MONEY_RE = re.compile(r"(0|[1-9][0-9]{0,8})\.[0-9]{2}")
CURRENCIES = ("USD", "EUR", "GBP", "INR")
CATEGORIES = ("travel", "meals", "lodging", "supplies", "software", "other")


class ValidationError(Exception):
    def __init__(self, field, message):
        super().__init__(message)
        self.field = field
        self.message = message


def is_money(s):
    return isinstance(s, str) and MONEY_RE.fullmatch(s) is not None


def format_money(d):
    return format(d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), "f")


def amount_usd(amount, currency, fx):
    exact = Decimal(amount) * Decimal(fx[currency])
    return format_money(exact)


def validate_body(raw):
    try:
        body = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, RecursionError):
        raise ValidationError(None, "body must be a JSON object")
    if not isinstance(body, dict):
        raise ValidationError(None, "body must be a JSON object")
    amt = body.get("amount")
    if not is_money(amt) or Decimal(amt) <= 0:
        raise ValidationError("amount", "amount must be a money string greater than zero")
    cur = body.get("currency")
    if not isinstance(cur, str) or cur not in CURRENCIES:
        raise ValidationError("currency", "unsupported currency")
    cat = body.get("category")
    if not isinstance(cat, str) or cat not in CATEGORIES:
        raise ValidationError("category", "unsupported category")
    desc = body.get("description")
    if (not isinstance(desc, str) or not 1 <= len(desc) <= 500 or desc.isspace()
            or any(0xD800 <= ord(c) <= 0xDFFF for c in desc)):
        raise ValidationError("description", "description must be 1-500 characters, not blank")
    return {"amount": amt, "currency": cur, "category": cat, "description": desc}


def validate_reason(raw):
    try:
        body = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, RecursionError):
        raise ValidationError(None, "body must be a JSON object")
    if not isinstance(body, dict):
        raise ValidationError(None, "body must be a JSON object")
    r = body.get("reason")
    if (not isinstance(r, str) or not 1 <= len(r) <= 500 or r.isspace()
            or any(0xD800 <= ord(c) <= 0xDFFF for c in r)):
        raise ValidationError("reason", "reason must be 1-500 characters, not blank")
    return r


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class ActionError(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


class Store:
    COLS = ("id, submitter_id, amount, currency, category, description, status, created_at,"
            " current_approver_id, rejection_reason, approvals_required, approvals")

    def __init__(self, db_path, seed_path):
        with open(seed_path, encoding="utf-8") as f:
            seed = json.load(f)
        self.users = {u["id"] for u in seed["users"]}
        self.manager = {u["id"]: u.get("manager_id") for u in seed["users"]}
        self.limit = {u["id"]: Decimal(u.get("approval_limit_usd") or "0") for u in seed["users"]}
        self.fx = seed["fx_to_usd"]
        self.threshold = Decimal(seed["two_level_threshold_usd"])
        self.lock = threading.Lock()
        self.db = sqlite3.connect(db_path, check_same_thread=False, isolation_level=None)
        self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                submitter_id TEXT NOT NULL, amount TEXT NOT NULL, currency TEXT NOT NULL,
                category TEXT NOT NULL, description TEXT NOT NULL,
                status TEXT NOT NULL, created_at TEXT NOT NULL,
                current_approver_id TEXT, rejection_reason TEXT);
            CREATE TABLE IF NOT EXISTS events (
                expense_id INTEGER NOT NULL, seq INTEGER NOT NULL, event TEXT NOT NULL,
                actor_id TEXT NOT NULL, from_status TEXT, to_status TEXT NOT NULL,
                at TEXT NOT NULL, assigned_to TEXT, reason TEXT,
                PRIMARY KEY (expense_id, seq));
            """
        )
        for table, col in (("expenses", "current_approver_id"), ("expenses", "rejection_reason"),
                           ("events", "assigned_to"), ("events", "reason"),
                           ("expenses", "approvals_required"), ("expenses", "approvals")):
            cols = [r[1] for r in self.db.execute("PRAGMA table_info(%s)" % table)]
            if col not in cols:
                self.db.execute("ALTER TABLE %s ADD COLUMN %s TEXT" % (table, col))

    def chain(self, user):
        out, seen = [], {user}
        m = self.manager.get(user)
        while m is not None and m not in seen:
            out.append(m)
            seen.add(m)
            m = self.manager.get(m)
        return out

    def _expense(self, r):
        return {
            "id": r[0], "submitter_id": r[1], "amount": r[2], "currency": r[3],
            "amount_usd": amount_usd(r[2], r[3], self.fx), "category": r[4],
            "description": r[5], "status": r[6], "created_at": r[7],
            "current_approver_id": r[8], "rejection_reason": r[9],
            "approvals_required": int(r[10] or 1), "approvals": json.loads(r[11] or "[]"),
        }

    def _event(self, eid, event, actor, frm, to, ts, assigned, reason=None):
        seq = self.db.execute("SELECT COALESCE(MAX(seq),0)+1 FROM events WHERE expense_id=?",
                              (eid,)).fetchone()[0]
        self.db.execute("INSERT INTO events (expense_id, seq, event, actor_id, from_status,"
                        " to_status, at, assigned_to, reason) VALUES (?,?,?,?,?,?,?,?,?)",
                        (eid, seq, event, actor, frm, to, ts, assigned, reason))

    def create(self, user, data):
        ts = now()
        mgr = self.manager.get(user)
        exact = Decimal(data["amount"]) * Decimal(self.fx[data["currency"]])
        need = 2 if exact >= self.threshold else 1
        with self.lock:
            self.db.execute("BEGIN")
            try:
                cur = self.db.execute(
                    "INSERT INTO expenses (submitter_id, amount, currency, category, description,"
                    " status, created_at, current_approver_id, approvals_required, approvals)"
                    " VALUES (?,?,?,?,?,'pending',?,?,?,'[]')",
                    (user, data["amount"], data["currency"], data["category"], data["description"],
                     ts, mgr, need))
                eid = cur.lastrowid
                self._event(eid, "submitted", user, None, "pending", ts, mgr)
                self.db.execute("COMMIT")
            except BaseException:
                self.db.execute("ROLLBACK")
                raise
        return self.get(user, str(eid))

    def list(self, user):
        with self.lock:
            rows = self.db.execute(
                "SELECT " + self.COLS + " FROM expenses WHERE submitter_id=? ORDER BY id", (user,)).fetchall()
        return [self._expense(r) for r in rows]

    def approvals(self, user):
        with self.lock:
            rows = self.db.execute(
                "SELECT " + self.COLS + " FROM expenses WHERE status='pending'"
                " AND current_approver_id=? ORDER BY id", (user,)).fetchall()
        return [self._expense(r) for r in rows]

    def _row(self, user, sid):
        """Row visible to user, or None. Caller must hold the lock."""
        if not re.fullmatch(r"[1-9][0-9]*", sid) or len(sid) > 18:
            return None
        r = self.db.execute("SELECT " + self.COLS + " FROM expenses WHERE id=?", (int(sid),)).fetchone()
        if r is None or not (r[1] == user or user in self.chain(r[1])):
            return None
        return r

    def get(self, user, sid):
        with self.lock:
            r = self._row(user, sid)
        return self._expense(r) if r else None

    def audit(self, user, sid):
        with self.lock:
            if self._row(user, sid) is None:
                return None
            rows = self.db.execute(
                "SELECT seq, event, actor_id, from_status, to_status, at, assigned_to, reason"
                " FROM events WHERE expense_id=? ORDER BY seq", (int(sid),)).fetchall()
        keys = ("seq", "event", "actor_id", "from_status", "to_status", "at", "assigned_to", "reason")
        return [dict(zip(keys, r)) for r in rows]

    def act(self, user, sid, action, raw):
        """action: 'approve' or 'reject'. Raises ActionError / ValidationError."""
        with self.lock:
            r = self._row(user, sid)
            if r is None:
                raise ActionError(404, "not_found", "expense not found")
            eid, submitter, status, approver = r[0], r[1], r[6], r[8]
            if user == submitter:
                raise ActionError(403, "forbidden", "cannot act on own expense")
            if status != "pending":
                raise ActionError(409, "invalid_state", "expense is not pending")
            if approver != user:
                raise ActionError(403, "forbidden", "not the current approver")
            reason = validate_reason(raw) if action == "reject" else None
            ts = now()
            approvals = json.loads(r[11] or "[]")
            required = int(r[10] or 1)
            if action == "reject":
                event, new_status, assigned = "rejected", "rejected", None
            else:
                exact = Decimal(r[2]) * Decimal(self.fx[r[3]])
                if exact <= self.limit[user]:
                    if required == 2 and not approvals:
                        assigned = self.manager.get(user)
                        if assigned is None:
                            raise ActionError(403, "forbidden", "no manager for second approval")
                        event, new_status = "first_approval", "pending"
                    else:
                        event, new_status, assigned = "approved", "approved", None
                    approvals = approvals + [user]
                else:
                    assigned = self.manager.get(user)
                    if assigned is None:
                        raise ActionError(403, "forbidden", "no manager to escalate to")
                    event, new_status = "escalated", "pending"
            self.db.execute("BEGIN")
            try:
                self.db.execute(
                    "UPDATE expenses SET status=?, current_approver_id=?, rejection_reason=?, approvals=? WHERE id=?",
                    (new_status, assigned, reason, json.dumps(approvals), eid))
                self._event(eid, event, user, "pending", new_status, ts, assigned, reason)
                self.db.execute("COMMIT")
            except BaseException:
                self.db.execute("ROLLBACK")
                raise
            r = self.db.execute("SELECT " + self.COLS + " FROM expenses WHERE id=?", (eid,)).fetchone()
        return self._expense(r)
