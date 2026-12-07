"""HTTP layer implementing contracts/api.md (stdlib only)."""
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import money
from .store import Store

CATEGORIES = ("travel", "meals", "lodging", "supplies", "software", "other")
_ID_RE = re.compile(r"[1-9][0-9]*")
_PATH_RE = re.compile(r"/expenses/([^/]*)(/audit)?")


class ApiError(Exception):
    def __init__(self, status, code, message, field=None):
        super().__init__(message)
        self.status, self.code, self.message, self.field = status, code, message, field


def _bad(field, msg):
    return ApiError(422, "validation_error", msg, field)


def _has_surrogate(s):
    try:
        s.encode("utf-8")
    except UnicodeEncodeError:
        return True
    return False


def validate_body(body):
    """Return the four validated fields or raise ApiError(422)."""
    if not isinstance(body, dict):
        raise _bad(None, "body must be a JSON object")
    if not money.is_valid_amount(body.get("amount")):
        raise _bad("amount", "amount must be a string > 0 with exactly two decimal places")
    cur = body.get("currency")
    if not isinstance(cur, str) or cur not in money.CURRENCIES:
        raise _bad("currency", "currency must be one of USD, EUR, GBP, INR")
    cat = body.get("category")
    if not isinstance(cat, str) or cat not in CATEGORIES:
        raise _bad("category", "category is not allowed")
    d = body.get("description")
    if not isinstance(d, str) or not 1 <= len(d) <= 500 or d.isspace() or _has_surrogate(d):
        raise _bad("description", "description must be 1-500 characters, not only whitespace")
    return {k: body[k] for k in ("amount", "currency", "category", "description")}


class Service:
    def __init__(self, store, users, fx):
        self.store, self.users, self.fx = store, users, fx

    def expense_view(self, e):
        return {
            "id": e["id"],
            "submitter_id": e["submitter_id"],
            "amount": e["amount"],
            "currency": e["currency"],
            "amount_usd": money.amount_usd(e["amount"], self.fx[e["currency"]]),
            "category": e["category"],
            "description": e["description"],
            "status": e["status"],
            "created_at": e["created_at"],
        }

    def _visible(self, caller, raw_id):
        if not _ID_RE.fullmatch(raw_id):
            raise ApiError(404, "not_found", "expense not found")
        e = self.store.get_expense(int(raw_id))
        if e is None or e["submitter_id"] != caller:
            raise ApiError(404, "not_found", "expense not found")
        return e

    def handle(self, method, path, headers, raw_body):
        """Return (status, dict) or raise ApiError."""
        path = path.split("?", 1)[0]
        if method == "GET" and path == "/health":
            return 200, {"status": "ok"}
        caller = headers.get("X-User-Id")
        if not caller or caller not in self.users:
            raise ApiError(401, "unauthenticated", "missing or unknown X-User-Id")
        if path == "/expenses" and method == "POST":
            try:
                body = json.loads(raw_body.decode("utf-8"))
            except (ValueError, UnicodeDecodeError, RecursionError):
                body = None
            v = validate_body(body)
            e = self.store.create_expense(
                caller, v["amount"], v["currency"], v["category"], v["description"]
            )
            return 201, self.expense_view(e)
        if path == "/expenses" and method == "GET":
            return 200, {"items": [self.expense_view(e) for e in self.store.list_expenses(caller)]}
        m = _PATH_RE.fullmatch(path)
        if m and method == "GET":
            e = self._visible(caller, m.group(1))
            if m.group(2):
                return 200, {"items": self.store.events(e["id"])}
            return 200, self.expense_view(e)
        raise ApiError(404, "not_found", "no such resource")


def make_handler(service):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        disable_nagle_algorithm = True

        def _respond(self, status, payload):
            data = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _run(self, method):
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = 0
            raw = self.rfile.read(n) if n > 0 else b""
            try:
                status, payload = service.handle(method, self.path, self.headers, raw)
            except ApiError as e:
                status = e.status
                payload = {"error": {"code": e.code, "message": e.message, "field": e.field}}
            except Exception:
                status = 500
                payload = {"error": {"code": "internal_error", "message": "internal error", "field": None}}
            self._respond(status, payload)

        def do_GET(self):
            self._run("GET")

        def do_POST(self):
            self._run("POST")

        def do_PUT(self):
            self._run("PUT")

        def do_DELETE(self):
            self._run("DELETE")

        def do_PATCH(self):
            self._run("PATCH")

        def log_message(self, *args):
            pass

    return Handler


def create_server(port, db_path, seed_path):
    with open(seed_path, encoding="utf-8") as f:
        seed = json.load(f)
    users = {u["id"] for u in seed["users"]}
    service = Service(Store(db_path), users, seed["fx_to_usd"])
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(service))
    server.daemon_threads = True
    return server
