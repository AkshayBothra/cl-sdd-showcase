import json
import re
import sqlite3
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .logic import ValidationError, validate_expense, usd_display

LOCK = threading.Lock()
ID_RE = re.compile(r"[1-9][0-9]{0,17}")
COLS = "id,submitter_id,amount,currency,category,description,status,created_at"


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def init_db(path):
    c = sqlite3.connect(path)
    c.executescript("""
    CREATE TABLE IF NOT EXISTS expenses(
      id INTEGER PRIMARY KEY AUTOINCREMENT, submitter_id TEXT NOT NULL,
      amount TEXT NOT NULL, currency TEXT NOT NULL, category TEXT NOT NULL,
      description TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS events(
      expense_id INTEGER NOT NULL, seq INTEGER NOT NULL, event TEXT NOT NULL,
      actor_id TEXT NOT NULL, from_status TEXT, to_status TEXT NOT NULL, at TEXT NOT NULL,
      PRIMARY KEY(expense_id, seq));
    """)
    c.commit()
    c.close()


def make_handler(db_path, users, fx):
    def expense_obj(r):
        return {"id": r[0], "submitter_id": r[1], "amount": r[2], "currency": r[3],
                "amount_usd": usd_display(r[2], fx[r[3]]), "category": r[4],
                "description": r[5], "status": r[6], "created_at": r[7]}

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def parse_request(self):
            # Record raw header lines: the stdlib parser strips leading whitespace
            # from values, but X-User-Id must be compared exactly.
            real = self.rfile
            lines = []

            class Tap:
                def readline(s, *a):
                    ln = real.readline(*a)
                    lines.append(ln)
                    return ln

                def __getattr__(s, n):
                    return getattr(real, n)

            self.rfile = Tap()
            try:
                ok = super().parse_request()
            finally:
                self.rfile = real
            self.raw_uid = None
            for ln in lines:
                k, sep, v = ln.decode("latin-1").partition(":")
                if sep and k.lower() == "x-user-id":
                    self.raw_uid = v.rstrip("\r\n")
                    if self.raw_uid[:1] == " ":
                        self.raw_uid = self.raw_uid[1:]  # single conventional space after colon
                    break
            return ok

        def send(self, status, obj):
            data = json.dumps(obj).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def err(self, status, code, msg, field=None):
            self.send(status, {"error": {"code": code, "message": msg, "field": field}})

        def body(self):
            n = int(self.headers.get("Content-Length") or 0)
            return self.rfile.read(n) if n > 0 else b""

        def handle_any(self, method):
            raw = self.body()
            path = self.path.split("?", 1)[0]
            if method == "GET" and path == "/health":
                return self.send(200, {"status": "ok"})
            uid = self.raw_uid
            if not uid or uid not in users:
                return self.err(401, "unauthenticated", "missing or unknown X-User-Id")
            if path == "/expenses" and method == "POST":
                try:
                    try:
                        body = json.loads(raw.decode("utf-8"))
                    except (ValueError, RecursionError):
                        raise ValidationError(None, "body is not valid JSON")
                    a, c, cat, d = validate_expense(body)
                except ValidationError as e:
                    return self.err(422, "validation_error", e.message, e.field)
                with LOCK:
                    conn = sqlite3.connect(db_path)
                    try:
                        t = now()
                        cur = conn.execute(
                            "INSERT INTO expenses(submitter_id,amount,currency,category,description,status,created_at)"
                            " VALUES(?,?,?,?,?,'pending',?)", (uid, a, c, cat, d, t))
                        eid = cur.lastrowid
                        conn.execute("INSERT INTO events VALUES(?,1,'submitted',?,NULL,'pending',?)", (eid, uid, t))
                        conn.commit()
                        row = conn.execute("SELECT " + COLS + " FROM expenses WHERE id=?", (eid,)).fetchone()
                    finally:
                        conn.close()
                return self.send(201, expense_obj(row))
            if method != "GET":
                return self.err(404, "not_found", "not found")
            conn = sqlite3.connect(db_path)
            try:
                if path == "/expenses":
                    rows = conn.execute("SELECT " + COLS + " FROM expenses WHERE submitter_id=? ORDER BY id",
                                        (uid,)).fetchall()
                    return self.send(200, {"items": [expense_obj(r) for r in rows]})
                m = re.fullmatch(r"/expenses/([^/]*)(/audit)?", path)
                if m and ID_RE.fullmatch(m.group(1)):
                    eid = int(m.group(1))
                    row = conn.execute("SELECT " + COLS + " FROM expenses WHERE id=? AND submitter_id=?",
                                       (eid, uid)).fetchone()
                    if row:
                        if not m.group(2):
                            return self.send(200, expense_obj(row))
                        ev = conn.execute("SELECT seq,event,actor_id,from_status,to_status,at FROM events"
                                          " WHERE expense_id=? ORDER BY seq", (eid,)).fetchall()
                        return self.send(200, {"items": [
                            {"seq": e[0], "event": e[1], "actor_id": e[2], "from_status": e[3],
                             "to_status": e[4], "at": e[5]} for e in ev]})
                return self.err(404, "not_found", "not found")
            finally:
                conn.close()

        def do_GET(self):
            self.handle_any("GET")

        def do_POST(self):
            self.handle_any("POST")

        do_PUT = do_DELETE = do_PATCH = do_POST

    return H


def run(port, db, seed):
    with open(seed, encoding="utf-8") as f:
        s = json.load(f)
    users = {u["id"] for u in s["users"]}
    init_db(db)
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(db, users, s["fx_to_usd"]))
    srv.daemon_threads = True
    srv.serve_forever()
