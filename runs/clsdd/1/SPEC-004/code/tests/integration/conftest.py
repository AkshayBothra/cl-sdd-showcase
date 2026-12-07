import os
import socket
import subprocess
import sys
import time

import httpx
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Service:
    def __init__(self, db):
        self.db = str(db)
        self.proc = None
        self.port = None

    def start(self):
        self.port = _free_port()
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "app", "--port", str(self.port), "--db", self.db,
             "--seed", "seed/org.json"],
            cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.time() + 10
        while time.time() < deadline:
            try:
                if httpx.get(self.url + "/health", timeout=1).status_code == 200:
                    return
            except httpx.HTTPError:
                time.sleep(0.1)
        raise RuntimeError("service did not become ready")

    def stop(self):
        if self.proc:
            self.proc.terminate()
            self.proc.wait(timeout=10)
            self.proc = None

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"

    def req(self, method, path, user=None, **kw):
        headers = dict(kw.pop("headers", {}))
        if user is not None:
            headers["X-User-Id"] = user
        return httpx.request(method, self.url + path, headers=headers, timeout=5, **kw)

    def post(self, body, user="u-emp-01", **kw):
        return self.req("POST", "/expenses", user, json=body, **kw)


@pytest.fixture(scope="module")
def svc(tmp_path_factory):
    s = Service(tmp_path_factory.mktemp("db") / "t.db")
    s.start()
    yield s
    s.stop()


@pytest.fixture()
def fresh(tmp_path):
    s = Service(tmp_path / "f.db")
    s.start()
    yield s
    s.stop()


VALID = {"amount": "925.93", "currency": "EUR", "category": "travel",
         "description": "Train to Lyon"}
