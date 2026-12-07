import json
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from app.handlers import JSON_CONTENT_TYPE, dispatch

HOST = "127.0.0.1"


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _respond(self, method):
        result = dispatch(method, urlsplit(self.path).path)
        if result is None:
            status, body = 404, b'{"error": {"code": "not_found", "message": "not found", "field": null}}'
        else:
            status, body = result
        self.send_response(status)
        self.send_header("Content-Type", JSON_CONTENT_TYPE)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if method != "HEAD":
            self.wfile.write(body)

    def do_GET(self):
        self._respond("GET")

    def log_message(self, format, *args):
        pass


def prepare(db_path, seed_path):
    with open(seed_path, encoding="utf-8") as f:
        json.load(f)
    sqlite3.connect(db_path).close()


def serve(port, db_path, seed_path):
    prepare(db_path, seed_path)
    server = ThreadingHTTPServer((HOST, port), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
