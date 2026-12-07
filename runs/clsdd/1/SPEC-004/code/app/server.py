"""HTTP layer for the expense service (contracts/api.md)."""
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import approvals, money
from .store import Store

_ID_RE = re.compile(r"[1-9][0-9]*")
_ITEM_RE = re.compile(r"/expenses/([^/]*)(/audit|/approve|/reject)?")


def make_server(port, db_path, seed_path):
    with open(seed_path, encoding="utf-8") as f:
        seed = json.load(f)
    users = {u["id"] for u in seed["users"]}
    org = approvals.Org(seed["users"])
    action_lock = threading.Lock()
    fx = seed["fx_to_usd"]
    threshold = seed["two_level_threshold_usd"]
    store = Store(db_path)

    class _TeeReader:
        """Records header lines as read, so X-User-Id can be compared without the
        whitespace trimming the stdlib header parser applies (contract section 4)."""

        def __init__(self, inner):
            self._inner = inner
            self.lines = []

        def readline(self, *a):
            line = self._inner.readline(*a)
            self.lines.append(line)
            return line

        def __getattr__(self, name):
            return getattr(self._inner, name)

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def setup(self):
            super().setup()
            self.rfile = _TeeReader(self.rfile)

        def parse_request(self):
            self.rfile.lines = []
            ok = super().parse_request()
            self._raw_user = None
            for line in self.rfile.lines:
                if line[:10].lower() == b"x-user-id:":
                    value = line[10:].rstrip(b"\r\n").decode("latin-1")
                    if self._raw_user is None:
                        self._raw_user = value
            return ok

        def _identity(self):
            """Header value exactly as sent (a single optional space after the colon
            is the conventional separator and is not part of the value)."""
            raw = self._raw_user
            if raw is None:
                return None
            return raw[1:] if raw[:1] == " " else raw

        def log_message(self, *a):
            pass

        def _send(self, status, obj):
            data = json.dumps(obj).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _err(self, status, code, message, field=None):
            self._send(status, {"error": {"code": code, "message": message, "field": field}})

        def _body(self):
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = 0
            return self.rfile.read(n) if n > 0 else b""

        def _route(self, method):
            path = self.path.split("?", 1)[0]
            raw = self._body() if method == "POST" else b""
            if path == "/health" and method == "GET":
                return self._send(200, {"status": "ok"})
            m = _ITEM_RE.fullmatch(path)
            known = (path == "/expenses" and method in ("GET", "POST")) or (
                path == "/approvals" and method == "GET") or (
                m and (method == "GET" if m.group(2) in (None, "/audit")
                       else method == "POST"))
            if not known:
                return self._err(404, "not_found", "no such resource")
            user = self._identity()
            if not user or user not in users:
                return self._err(401, "unauthenticated", "missing or unknown X-User-Id")
            if path == "/expenses":
                if method == "GET":
                    return self._send(200, {"items": store.list_for(user)})
                return self._create(user, raw)
            if path == "/approvals":
                return self._send(200, {"items": store.pending_for(user)})
            sid, action = m.group(1), m.group(2)
            audit = action == "/audit"
            exp = None
            # Ids beyond 19 digits or 2**63-1 cannot exist (SQLite INTEGER);
            # check length before int() to avoid huge-int conversion errors.
            if (sid.isascii() and len(sid) <= 19 and _ID_RE.fullmatch(sid)
                    and int(sid) <= 2**63 - 1):
                exp = store.get(int(sid))
            if exp is None or not org.can_see(user, exp["submitter_id"]):
                return self._err(404, "not_found", "expense not found")
            if action in ("/approve", "/reject"):
                return self._act(user, exp["id"], action, raw)
            if audit:
                return self._send(200, {"items": store.events(exp["id"])})
            return self._send(200, exp)

        def _act(self, user, eid, action, raw):
            with action_lock:
                exp = store.get(eid)  # re-read under the lock
                if exp["submitter_id"] == user:
                    return self._err(403, "forbidden", "cannot act on your own expense")
                if exp["status"] != "pending":
                    return self._err(409, "invalid_state", "expense is not pending")
                if exp["current_approver_id"] != user:
                    return self._err(403, "forbidden", "not the current approver")
                if action == "/reject":
                    try:
                        body = json.loads(raw.decode("utf-8"))
                    except (ValueError, RecursionError):
                        return self._err(422, "validation_error", "body is not valid JSON", None)
                    bad = approvals.validate_reason(body)
                    if bad:
                        return self._err(422, "validation_error", bad[1], bad[0])
                    return self._send(200, store.transition(
                        eid, user, "rejected", "rejected", None, body["reason"]))
                usd = approvals.exact_usd(exp["amount"], exp["currency"], fx)
                if org.within_limit(user, usd):
                    if exp["approvals_required"] == 2 and not exp["approvals"]:
                        mgr = org.manager.get(user)
                        if mgr is None:
                            return self._err(403, "forbidden", "no second approver")
                        out = store.transition(eid, user, "first_approval", "pending",
                                               mgr, approved_by=user)
                    else:
                        out = store.transition(eid, user, "approved", "approved", None,
                                               approved_by=user)
                else:
                    mgr = org.manager.get(user)
                    if mgr is None:
                        return self._err(403, "forbidden", "no one to escalate to")
                    out = store.transition(eid, user, "escalated", "pending", mgr)
                self._send(200, out)

        def _create(self, user, raw):
            try:
                body = json.loads(raw.decode("utf-8"))
            except (ValueError, RecursionError):
                return self._err(422, "validation_error", "body is not valid JSON", None)
            bad = money.validate_expense_body(body)
            if bad:
                return self._err(422, "validation_error", bad[1], bad[0])
            usd = money.amount_usd(body["amount"], body["currency"], fx)
            exp = store.create(user, body["amount"], body["currency"], usd,
                               body["category"], body["description"],
                               org.manager.get(user),
                               approvals.required_approvals(
                                   body["amount"], body["currency"], fx, threshold))
            self._send(201, exp)

        def do_GET(self):
            self._route("GET")

        def do_POST(self):
            self._route("POST")

    ThreadingHTTPServer.daemon_threads = True
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
