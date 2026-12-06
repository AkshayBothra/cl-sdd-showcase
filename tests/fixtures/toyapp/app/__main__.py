"""Toy service used by the arm-runner tests: stdlib only, serves GET /health."""
import argparse
import http.server
import json

p = argparse.ArgumentParser()
p.add_argument("--port", type=int, required=True)
p.add_argument("--db")
p.add_argument("--seed")
args = p.parse_args()


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        code = 200 if self.path == "/health" else 404
        body = json.dumps({"status": "ok"} if code == 200 else {"detail": "not found"}).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


http.server.ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()
