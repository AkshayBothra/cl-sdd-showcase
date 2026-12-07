"""Adversarial black-box tests for SPEC-000 (health and ping)."""
import http.client
import json
import os
import urllib.parse

import pytest

BASE = os.environ.get("CL_SDD_BASE_URL")


@pytest.fixture(autouse=True)
def _need_base():
    if not BASE:
        pytest.skip("CL_SDD_BASE_URL not set")


def call(path, method="GET", headers=None, body=None):
    u = urllib.parse.urlparse(BASE)
    c = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
    try:
        c.request(method, path, body=body, headers=headers or {})
        r = c.getresponse()
        raw = r.read()
        return r.status, r.getheader("Content-Type"), raw, r.version
    finally:
        c.close()


def is_json_ct(ct):
    return ct is not None and ct.split(";")[0].strip().lower() == "application/json"


HEADERS = [
    {},
    {"X-User-Id": "u-emp-01"},
    {"X-User-Id": "no-such-user"},
    {"X-User-Id": ""},
    {"X-User-Id": "  U-EMP-01 "},
    {"x-user-id": "u-emp-01"},
]


@pytest.mark.parametrize("h", HEADERS)
def test_SPEC_000_AC1_health_any_identity(h):
    st, ct, raw, _ = call("/health", headers=h)
    assert st == 200
    assert is_json_ct(ct), ct
    assert json.loads(raw) == {"status": "ok"}


def test_SPEC_000_AC1_health_body_is_exact_object():
    st, ct, raw, ver = call("/health")
    body = json.loads(raw)
    assert list(body.keys()) == ["status"]
    assert body["status"] == "ok" and isinstance(body["status"], str)
    assert ver == 11  # HTTP/1.1


def test_SPEC_000_AC1_health_repeated_stable():
    for _ in range(25):
        st, _, raw, _ = call("/health")
        assert st == 200 and json.loads(raw) == {"status": "ok"}


def test_SPEC_000_AC1_health_query_string_does_not_break():
    st, ct, raw, _ = call("/health?x=1", headers={"X-User-Id": "bogus"})
    assert st == 200 and json.loads(raw) == {"status": "ok"}


@pytest.mark.parametrize("h", HEADERS)
def test_SPEC_000_AC2_ping_any_identity(h):
    st, ct, raw, _ = call("/ping", headers=h)
    assert st == 200
    assert is_json_ct(ct), ct
    assert json.loads(raw) == {"pong": True}


def test_SPEC_000_AC2_ping_pong_is_boolean_not_string():
    st, ct, raw, _ = call("/ping")
    body = json.loads(raw)
    assert list(body.keys()) == ["pong"]
    assert body["pong"] is True
    assert b'"true"' not in raw


@pytest.mark.parametrize("q", ["?", "?x=1", "?pong=false", "?a=b&a=c", "?%00=%ff", "?" + "a" * 4000, "?format=xml"])
def test_SPEC_000_AC2_ping_query_string_ignored(q):
    st, ct, raw, _ = call("/ping" + q)
    assert st == 200
    assert is_json_ct(ct), ct
    assert json.loads(raw) == {"pong": True}


def test_SPEC_000_AC2_ping_query_and_header_combined():
    st, ct, raw, _ = call("/ping?x=1", headers={"X-User-Id": "nobody"})
    assert st == 200 and is_json_ct(ct) and json.loads(raw) == {"pong": True}


def test_SPEC_000_AC2_ping_repeated_stable():
    for _ in range(25):
        st, _, raw, _ = call("/ping")
        assert st == 200 and json.loads(raw) == {"pong": True}


def test_SPEC_000_AC2_ping_valid_utf8_json_bytes():
    _, _, raw, _ = call("/ping")
    json.loads(raw.decode("utf-8"))
