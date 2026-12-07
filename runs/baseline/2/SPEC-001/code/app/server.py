"""Expense service (SPEC-001), stdlib only."""
import json
import re
import sqlite3
import threading
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MONEY_RE = re.compile(r"(0|[1-9][0-9]{0,8})\.[0-9]{2}")
ID_RE = re.compile(r"[1-9][0-9]*")
CURRENCIES = ("USD", "EUR", "GBP", "INR")
CATEGORIES = ("travel", "meals", "lodging", "supplies", "software", "other")

SCHEMA = """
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
  expense_id INTEGER NOT NULL,
  seq INTEGER NOT NULL,
  event TEXT NOT NULL,
  actor_id TEXT NOT NULL,
  from_status TEXT,
  to_status TEXT NOT NULL,
  at TEXT NOT NULL,
  PRIMARY KEY (expense_id, seq)
);
"""


def now_ts():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def money(d: Decimal) -> str:
    return format(d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), "f")


class Store:
    def __init__(self, db_path, seed_path):
        with open(seed_path, encoding="utf-8") as f:
            seed = json.load(f)
        self.users = {u["id"] for u in seed["users"]}
        self.fx = {k: Decimal(v) for k, v in seed["fx_to_usd"].items()}
        self.lock = threading.Lock()
        self.db = sqlite3.connect(db_path, check_same_thread=False)
        self.db.executescript(SCHEMA)
        self.db.commit()

    def expense_dict(self, row):
        id_, sub, amount, cur, cat, desc, status, created = row
        usd = Decimal(amount) * self.fx[cur]
        return {
            "id": id_,
            "submitter_id": sub,
            "amount": amount,
            "currency": cur,
            "amount_usd": money(usd),
            "category": cat,
            "description": json.loads(desc),
            "status": status,
            "created_at": created,
        }

    def create(self, user, amount, cur, cat, desc):
        ts = now_ts()
        with self.lock:
            c = self.db.cursor()
            try:
                c.execute(
                    "INSERT INTO expenses (submitter_id, amount, currency, category,"
                    " description, status, created_at) VALUES (?,?,?,?,?,?,?)",
                    (user, amount, cur, cat, json.dumps(desc), "pending", ts),
                )
                eid = c.lastrowid
                c.execute(
                    "INSERT INTO events VALUES (?,?,?,?,?,?,?)",
                    (eid, 1, "submitted", user, None, "pending", ts),
                )
                self.db.commit()
            except Exception:
                self.db.rollback()
                raise
            row = c.execute("SELECT * FROM expenses WHERE id=?", (eid,)).fetchone()
        return self.expense_dict(row)

    def list_for(self, user):
        with self.lock:
            rows = self.db.execute(
                "SELECT * FROM expenses WHERE submitter_id=? ORDER BY id", (user,)
            ).fetchall()
        return [self.expense_dict(r) for r in rows]

    def get(self, user, eid):
        with self.lock:
            row = self.db.execute(
                "SELECT * FROM expenses WHERE id=? AND submitter_id=?", (eid, user)
            ).fetchone()
        return self.expense_dict(row) if row else None

    def audit(self, user, eid):
        with self.lock:
            ok = self.db.execute(
                "SELECT 1 FROM expenses WHERE id=? AND submitter_id=?", (eid, user)
            ).fetchone()
            if not ok:
                return None
            rows = self.db.execute(
                "SELECT seq, event, actor_id, from_status, to_status, at FROM events"
                " WHERE expense_id=? ORDER BY seq",
                (eid,),
            ).fetchall()
        keys = ("seq", "event", "actor_id", "from_status", "to_status", "at")
        return [dict(zip(keys, r)) for r in rows]


class ValidationError(Exception):
    def __init__(self, field, message):
        self.field, self.message = field, message


def validate(body):
    if not isinstance(body, dict):
        raise ValidationError(None, "body must be a JSON object")
    amount = body.get("amount")
    if not (isinstance(amount, str) and MONEY_RE.fullmatch(amount)):
        raise ValidationError("amount", "amount must be a money string with exactly two decimal places")
    if Decimal(amount) <= 0:
        raise ValidationError("amount", "amount must be greater than zero")
    cur = body.get("currency")
    if not (isinstance(cur, str) and cur in CURRENCIES):
        raise ValidationError("currency", "currency must be one of USD, EUR, GBP, INR")
    cat = body.get("category")
    if not (isinstance(cat, str) and cat in CATEGORIES):
        raise ValidationError("category", "invalid category")
    desc = body.get("description")
    if not (isinstance(desc, str) and 1 <= len(desc) <= 500 and not desc.isspace()):
        raise ValidationError("description", "description must be 1-500 characters and not blank")
    return amount, cur, cat, desc


class _RecordingReader:
    """Proxy for rfile that records lines read, so raw header values are kept."""

    def __init__(self, f):
        self._f = f
        self.lines = []

    def readline(self, *a):
        line = self._f.readline(*a)
        self.lines.append(line)
        return line

    def __getattr__(self, name):
        return getattr(self._f, name)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    store: Store = None

    def setup(self):
        super().setup()
        self.rfile = _RecordingReader(self.rfile)

    def parse_request(self):
        self.rfile.lines.clear()
        ok = super().parse_request()
        self.raw_user_id = None
        for line in self.rfile.lines:
            name, sep, value = line.partition(b":")
            if sep and name.lower() == b"x-user-id":
                value = value.rstrip(b"\r\n")
                if value.startswith(b" "):
                    value = value[1:]
                self.raw_user_id = value.decode("latin-1")
                break
        return ok

    def log_message(self, *a):
        pass

    def send_json(self, status, obj):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8", "surrogatepass")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def error(self, status, code, message, field=None):
        self.send_json(status, {"error": {"code": code, "message": message, "field": field}})

    def read_body(self):
        te = self.headers.get("Transfer-Encoding", "")
        if "chunked" in te.lower():
            chunks = []
            while True:
                size = int(self.rfile.readline().split(b";")[0].strip() or b"0", 16)
                if size == 0:
                    while self.rfile.readline().strip():
                        pass
                    break
                chunks.append(self.rfile.read(size))
                self.rfile.readline()
            return b"".join(chunks)
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        return self.rfile.read(n) if n > 0 else b""

    def handle_any(self, method):
        body = self.read_body()
        path = self.path.split("?", 1)[0].split("#", 1)[0]
        if path == "/health":
            if method == "GET":
                return self.send_json(200, {"status": "ok"})
            return self.error(404, "not_found", "not found")
        user = self.raw_user_id
        if not user or user not in self.store.users:
            return self.error(401, "unauthenticated", "missing or unknown X-User-Id")

        if path == "/expenses":
            if method == "POST":
                try:
                    try:
                        parsed = json.loads(body.decode("utf-8"))
                    except (ValueError, UnicodeDecodeError):
                        raise ValidationError(None, "body is not valid JSON")
                    amount, cur, cat, desc = validate(parsed)
                except ValidationError as e:
                    return self.error(422, "validation_error", e.message, e.field)
                return self.send_json(201, self.store.create(user, amount, cur, cat, desc))
            if method == "GET":
                return self.send_json(200, {"items": self.store.list_for(user)})
        else:
            m = re.fullmatch(r"/expenses/([^/]*)(/audit)?", path)
            if m and method == "GET":
                if ID_RE.fullmatch(m.group(1)):
                    eid = int(m.group(1))
                    if eid < 2**63:
                        if m.group(2):
                            items = self.store.audit(user, eid)
                            if items is not None:
                                return self.send_json(200, {"items": items})
                        else:
                            e = self.store.get(user, eid)
                            if e is not None:
                                return self.send_json(200, e)
                return self.error(404, "not_found", "expense not found")
        return self.error(404, "not_found", "not found")

    def do_GET(self):
        self.handle_any("GET")

    def do_POST(self):
        self.handle_any("POST")


def serve(port, db, seed):
    Handler.store = Store(db, seed)
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    srv.daemon_threads = True
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
