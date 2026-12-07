"""Toy held-out test for the dry run: SPEC-000 AC2 (GET /ping)."""
import os

import httpx
import pytest

BASE = os.environ["REFEREE_BASE_URL"]


@pytest.mark.spec("SPEC-000")
@pytest.mark.ac("AC2")
def test_ping_returns_pong_true():
    r = httpx.get(f"{BASE}/ping", params={"x": "1"}, headers={"X-User-Id": "nobody"}, timeout=10)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/json")
    assert r.json() == {"pong": True}
    assert r.json()["pong"] is True
