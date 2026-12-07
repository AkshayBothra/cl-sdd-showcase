"""SPEC-004 E2E: two-approval flows on a fresh database (TP-SPEC-004)."""
import os
import socket
import subprocess
import sys
import time

import httpx
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
EMP, MGR, VP, CEO = "u-emp-01", "u-mgr-eng", "u-vp-ops", "u-ceo"


@pytest.fixture()
def url(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen(
        [sys.executable, "-m", "app", "--port", str(port), "--db", str(tmp_path / "e.db"),
         "--seed", "seed/org.json"],
        cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    try:
        deadline = time.time() + 10
        while time.time() < deadline:
            try:
                if httpx.get(base + "/health", timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.1)
        else:
            raise RuntimeError("service did not become ready")
        yield base
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def call(base, method, path, user, **kw):
    return httpx.request(method, base + path, headers={"X-User-Id": user}, timeout=5, **kw)


def submit(base, amount):
    r = call(base, "POST", "/expenses", EMP, json={
        "amount": amount, "currency": "USD", "category": "travel", "description": "trip"})
    assert r.status_code == 201
    return r.json()["id"]


def test_spec004_ac2_ac3_ac4_escalate_then_approve_twice(url):
    """SPEC-004-AC2, SPEC-004-AC3, SPEC-004-AC4: escalated, first approval, second approval."""
    eid = submit(url, "6000.00")
    j = call(url, "POST", f"/expenses/{eid}/approve", MGR).json()
    assert (j["status"], j["approvals"], j["current_approver_id"]) == ("pending", [], VP)
    j = call(url, "POST", f"/expenses/{eid}/approve", VP).json()
    assert (j["status"], j["approvals"], j["current_approver_id"]) == ("pending", [VP], CEO)
    j = call(url, "POST", f"/expenses/{eid}/approve", CEO).json()
    assert (j["status"], j["approvals"], j["current_approver_id"]) == (
        "approved", [VP, CEO], None)
    items = call(url, "GET", f"/expenses/{eid}/audit", EMP).json()["items"]
    assert [x["event"] for x in items] == [
        "submitted", "escalated", "first_approval", "approved"]


def test_spec004_ac5_rejected_after_first_approval(url):
    """SPEC-004-AC5: first approver locked out; second approver rejects."""
    eid = submit(url, "1500.00")
    assert call(url, "POST", f"/expenses/{eid}/approve", MGR).status_code == 200
    assert call(url, "POST", f"/expenses/{eid}/approve", MGR).status_code == 403
    r = call(url, "POST", f"/expenses/{eid}/reject", VP, json={"reason": "no"})
    assert r.status_code == 200
    assert (r.json()["status"], r.json()["approvals"]) == ("rejected", [MGR])
