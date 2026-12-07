"""HTTP layer for the expense service (contracts/api.md)."""
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .money import CATEGORIES, CURRENCIES, is_positive_money

ID_RE = re.compile(r"[1-9][0-9]*", re.ASCII)
MAX_ID = 2**63 - 1  # SQLite INTEGER range; larger ids cannot exist
PATH_RE = re.compile(r"/expenses/([^/]*)(/audit|/approve|/reject)?")


class _LineTee:
    """Wraps a binary reader and records every line read through readline()."""

    def __init__(self, f):
        self._f = f
        self.lines = []

    def readline(self, *args):
        line = self._f.readline(*args)
        self.lines.append(line)
        return line

    def __getattr__(self, name):
        return getattr(self._f, name)


def _raw_header(lines, name):
    """Exact value of the first header `name` (lowercase bytes), or None.

    Exactly one optional space/tab after the colon is HTTP syntax; any further
    leading or trailing whitespace is part of the value (no trimming, spec B.3).
    """
    for line in lines:
        key, sep, val = line.partition(b":")
        if sep and key.lower() == name:
            val = val.rstrip(b"\r\n")
            if val[:1] in (b" ", b"\t"):
                val = val[1:]
            return val.decode("latin-1")
    return None


def validate(body):
    """Return None if valid, else (field, message) for the first invalid field."""
    if not isinstance(body, dict):
        return None, "body must be a JSON object"
    if not is_positive_money(body.get("amount")):
        return "amount", "amount must be a money string greater than zero with exactly two decimal places"
    cur = body.get("currency")
    if not isinstance(cur, str) or cur not in CURRENCIES:
        return "currency", "currency must be one of USD, EUR, GBP, INR"
    cat = body.get("category")
    if not isinstance(cat, str) or cat not in CATEGORIES:
        return "category", "category is not allowed"
    d = body.get("description")
    if not isinstance(d, str) or not 1 <= len(d) <= 500 or d.isspace():
        return "description", "description must be 1 to 500 characters and not only whitespace"
    try:
        d.encode("utf-8")
    except UnicodeEncodeError:
        return "description", "description must be valid Unicode text"
    return None


def parse_reason(raw):
    """Parse a reject body: the reason string, or (field, message) if invalid (delta D6)."""
    try:
        body = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        return None, "body must be a JSON object"
    if not isinstance(body, dict):
        return None, "body must be a JSON object"
    r = body.get("reason")
    if not isinstance(r, str) or not 1 <= len(r) <= 500 or r.isspace():
        return "reason", "reason must be 1 to 500 characters and not only whitespace"
    try:
        r.encode("utf-8")
    except UnicodeEncodeError:
        return "reason", "reason must be valid Unicode text"
    return r


def make_server(port: int, store, user_ids: set) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def parse_request(self):
            # http.server strips leading whitespace from header values, so the
            # exact X-User-Id value is recovered from the raw header lines.
            tee = _LineTee(self.rfile)
            real = self.rfile
            self.rfile = tee
            try:
                ok = super().parse_request()
            finally:
                self.rfile = real
            self._raw_user = _raw_header(tee.lines, b"x-user-id")
            return ok

        def _send(self, status, obj):
            data = json.dumps(obj).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _error(self, status, code, message, field=None):
            self._send(status, dict(error=dict(code=code, message=message, field=field)))

        def _handle(self, method):
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            raw = self.rfile.read(length) if length > 0 else b""
            path = self.path.split("?", 1)[0]
            if path == "/health" and method == "GET":
                return self._send(200, dict(status="ok"))
            caller = self._raw_user
            if caller is None or caller not in user_ids:
                return self._error(401, "unauthenticated", "missing or unknown X-User-Id")
            if path == "/expenses" and method == "POST":
                try:
                    body = json.loads(raw.decode("utf-8"))
                except (ValueError, RecursionError):
                    body = None
                bad = validate(body)
                if bad is not None:
                    return self._error(422, "validation_error", bad[1], bad[0])
                exp = store.create(
                    caller, body["amount"], body["currency"], body["category"], body["description"]
                )
                return self._send(201, exp)
            if path == "/expenses" and method == "GET":
                return self._send(200, dict(items=store.list(caller)))
            if path == "/approvals" and method == "GET":
                return self._send(200, dict(items=store.approvals(caller)))
            m = PATH_RE.fullmatch(path)
            if m and method == "POST" and m.group(2) in ("/approve", "/reject"):
                sid = m.group(1)
                if not (ID_RE.fullmatch(sid) and int(sid) <= MAX_ID):
                    return self._error(404, "not_found", "expense not found")
                res, err = store.act(int(sid), caller, m.group(2)[1:], lambda: parse_reason(raw))
                if err:
                    return self._error(err[0], err[1], err[2], err[3])
                return self._send(200, res)
            if m and method == "GET" and m.group(2) in (None, "/audit"):
                sid, audit = m.group(1), m.group(2)
                if ID_RE.fullmatch(sid) and int(sid) <= MAX_ID:
                    eid = int(sid)
                    res = store.audit(eid, caller) if audit else store.get(eid, caller)
                    if res is not None:
                        return self._send(200, dict(items=res) if audit else res)
                return self._error(404, "not_found", "expense not found")
            return self._error(404, "not_found", "not found")

        def do_GET(self):
            self._handle("GET")

        def do_POST(self):
            self._handle("POST")

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
