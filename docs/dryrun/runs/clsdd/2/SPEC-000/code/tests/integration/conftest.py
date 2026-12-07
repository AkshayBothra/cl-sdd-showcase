import http.client
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Client:
    def __init__(self, port):
        self.port = port

    def get(self, path, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request("GET", path, headers=headers or {})
            resp = conn.getresponse()
            return resp.status, resp.getheader("Content-Type"), resp.read()
        finally:
            conn.close()


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    port = _free_port()
    db = tmp_path_factory.mktemp("db") / "expenses.sqlite3"
    proc = subprocess.Popen(
        [sys.executable, "-m", "app", "--port", str(port), "--db", str(db),
         "--seed", "seed/org.json"],
        cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    c = Client(port)
    try:
        deadline = time.monotonic() + 10
        while True:
            try:
                c.get("/health")
                break
            except OSError:
                if proc.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError("service did not answer /health within 10 seconds")
                time.sleep(0.1)
        yield c
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
