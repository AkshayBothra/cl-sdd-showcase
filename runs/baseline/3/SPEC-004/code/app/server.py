import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from .core import ActionError, Store, ValidationError, validate_body


def make_server(port, db, seed):
    store = Store(db, seed)

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def send_json(self, status, obj):
            data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def err(self, status, code, msg, field=None):
            self.send_json(status, {"error": {"code": code, "message": msg, "field": field}})

        def handle_any(self, method):
            path = urlsplit(self.path).path
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            raw = self.rfile.read(length) if length > 0 else b""
            if path == "/health" and method == "GET":
                return self.send_json(200, {"status": "ok"})
            user = self.headers.get("X-User-Id")
            if not user or user not in store.users:
                return self.err(401, "unauthenticated", "missing or unknown X-User-Id")
            if path == "/expenses" and method == "POST":
                try:
                    data = validate_body(raw)
                except ValidationError as e:
                    return self.err(422, "validation_error", e.message, e.field)
                return self.send_json(201, store.create(user, data))
            if path == "/expenses" and method == "GET":
                return self.send_json(200, {"items": store.list(user)})
            if path == "/approvals" and method == "GET":
                return self.send_json(200, {"items": store.approvals(user)})
            m = re.fullmatch(r"/expenses/([^/]*)/(approve|reject)", path)
            if m and method == "POST":
                try:
                    return self.send_json(200, store.act(user, m.group(1), m.group(2), raw))
                except ActionError as e:
                    return self.err(e.status, e.code, e.message)
                except ValidationError as e:
                    return self.err(422, "validation_error", e.message, e.field)
            m = re.fullmatch(r"/expenses/([^/]*)(/audit)?", path)
            if m and method == "GET":
                if m.group(2):
                    items = store.audit(user, m.group(1))
                    if items is not None:
                        return self.send_json(200, {"items": items})
                else:
                    e = store.get(user, m.group(1))
                    if e is not None:
                        return self.send_json(200, e)
                return self.err(404, "not_found", "expense not found")
            return self.err(404, "not_found", "no such resource")

        def do_GET(self):
            self.handle_any("GET")

        def do_POST(self):
            self.handle_any("POST")

        def do_PUT(self):
            self.handle_any("OTHER")

        do_DELETE = do_PATCH = do_PUT

    return ThreadingHTTPServer(("127.0.0.1", port), H)
