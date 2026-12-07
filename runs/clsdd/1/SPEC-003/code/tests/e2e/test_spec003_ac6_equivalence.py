"""SPEC-003-AC6: app/ is unchanged by this spec, and a request replay gives identical
responses (timestamps aside) on the pre-spec service and the current one."""
import io
import json
import os
import re
import socket
import subprocess
import sys
import tarfile
import time

import httpx

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BASE_REF = "e19a872"  # last commit before SPEC-003 was added; app/ is unchanged since f80e079
TS = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z")


def git(*args, binary=False):
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=True)
    return r.stdout if binary else r.stdout.decode()


def test_spec003_ac6_app_unchanged():
    """SPEC-003-AC6: no file under app/ differs from before this spec"""
    assert git("diff", BASE_REF, "--", "app").strip() == ""
    assert git("status", "--porcelain", "--", "app").strip() == ""


def _port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _start(cwd, db):
    port = _port()
    p = subprocess.Popen([sys.executable, "-m", "app", "--port", str(port), "--db", str(db),
                          "--seed", "seed/org.json"], cwd=cwd,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    end = time.time() + 10
    while time.time() < end:
        try:
            if httpx.get(f"http://127.0.0.1:{port}/health", timeout=1).status_code == 200:
                return p, port
        except httpx.HTTPError:
            time.sleep(0.1)
    p.terminate()
    raise RuntimeError("service did not start")


EXP = {"amount": "10.00", "currency": "USD", "category": "travel", "description": "a"}
SEQUENCE = [
    ("GET", "/health", None, None),
    ("POST", "/expenses", "u-emp-01", EXP),
    ("POST", "/expenses", "u-emp-01", dict(EXP, amount="999999.99", currency="GBP")),
    ("POST", "/expenses", "u-emp-01", dict(EXP, amount="x")),
    ("POST", "/expenses", None, {}),
    ("GET", "/expenses", "u-emp-01", None),
    ("GET", "/expenses/1", "u-emp-01", None),
    ("GET", "/expenses/1", "u-emp-02", None),
    ("GET", "/expenses/99", "u-emp-01", None),
    ("GET", "/expenses/1/audit", "u-mgr-eng", None),
    ("GET", "/approvals", "u-mgr-eng", None),
    ("POST", "/expenses/1/approve", "u-emp-01", None),
    ("POST", "/expenses/2/reject", "u-mgr-eng", {}),
    ("POST", "/expenses/2/reject", "u-mgr-eng", {"reason": "no"}),
    ("POST", "/expenses/2/approve", "u-mgr-eng", None),
    ("POST", "/expenses/1/approve", "u-mgr-eng", None),
    ("POST", "/expenses/1/approve", "u-mgr-eng", None),
    ("GET", "/expenses/1/audit", "u-emp-01", None),
    ("GET", "/expenses", "u-mgr-eng", None),
]


def _replay(port):
    out = []
    for method, path, user, body in SEQUENCE:
        h = {"X-User-Id": user} if user else {}
        r = httpx.request(method, f"http://127.0.0.1:{port}{path}", headers=h,
                          json=body, timeout=5)
        out.append((r.status_code, TS.sub("<ts>", r.text)))
    return out


def test_spec003_ac6_request_replay_identical(tmp_path):
    """SPEC-003-AC6: same requests, same status and body apart from timestamps"""
    base = tmp_path / "base"
    base.mkdir()
    data = git("archive", "--format=tar", BASE_REF, "app", "seed", binary=True)
    tarfile.open(fileobj=io.BytesIO(data)).extractall(base)
    procs = []
    try:
        p1, port1 = _start(base, tmp_path / "b.db")
        procs.append(p1)
        p2, port2 = _start(ROOT, tmp_path / "c.db")
        procs.append(p2)
        before, after = _replay(port1), _replay(port2)
    finally:
        for p in procs:
            p.terminate()
            p.wait(timeout=10)
    assert before == after
    assert any(s == 201 for s, _ in before) and any(s >= 400 for s, _ in before)
