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


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class Store:
    COLS = "id, submitter_id, amount, currency, category, description, status, created_at"

    def __init__(self, db_path, seed_path):
        with open(seed_path, encoding="utf-8") as f:
            seed = json.load(f)
        self.users = {u["id"] for u in seed["users"]}
        self.fx = seed["fx_to_usd"]
        self.lock = threading.Lock()
        self.db = sqlite3.connect(db_path, check_same_thread=False, isolation_level=None)
        self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                submitter_id TEXT NOT NULL, amount TEXT NOT NULL, currency TEXT NOT NULL,
                category TEXT NOT NULL, description TEXT NOT NULL,
                status TEXT NOT NULL, created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS events (
                expense_id INTEGER NOT NULL, seq INTEGER NOT NULL, event TEXT NOT NULL,
                actor_id TEXT NOT NULL, from_status TEXT, to_status TEXT NOT NULL,
                at TEXT NOT NULL, PRIMARY KEY (expense_id, seq));
            """
        )

    def _expense(self, r):
        return {
            "id": r[0], "submitter_id": r[1], "amount": r[2], "currency": r[3],
            "amount_usd": amount_usd(r[2], r[3], self.fx), "category": r[4],
            "description": r[5], "status": r[6], "created_at": r[7],
        }

    def create(self, user, data):
        ts = now()
        with self.lock:
            self.db.execute("BEGIN")
            try:
                cur = self.db.execute(
                    "INSERT INTO expenses (submitter_id, amount, currency, category, description,"
                    " status, created_at) VALUES (?,?,?,?,?,'pending',?)",
                    (user, data["amount"], data["currency"], data["category"], data["description"], ts))
                eid = cur.lastrowid
                self.db.execute(
                    "INSERT INTO events VALUES (?,1,'submitted',?,NULL,'pending',?)", (eid, user, ts))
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

    def get(self, user, sid):
        if not re.fullmatch(r"[1-9][0-9]*", sid) or len(sid) > 18:
            return None
        with self.lock:
            r = self.db.execute(
                "SELECT " + self.COLS + " FROM expenses WHERE id=? AND submitter_id=?",
                (int(sid), user)).fetchone()
        return self._expense(r) if r else None

    def audit(self, user, sid):
        if self.get(user, sid) is None:
            return None
        with self.lock:
            rows = self.db.execute(
                "SELECT seq, event, actor_id, from_status, to_status, at FROM events"
                " WHERE expense_id=? ORDER BY seq", (int(sid),)).fetchall()
        keys = ("seq", "event", "actor_id", "from_status", "to_status", "at")
        return [dict(zip(keys, r)) for r in rows]
