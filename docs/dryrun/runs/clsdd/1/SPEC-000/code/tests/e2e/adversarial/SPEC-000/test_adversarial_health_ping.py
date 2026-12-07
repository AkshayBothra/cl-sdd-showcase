import http.client
import json
import os
import urllib.parse

import pytest

BASE = os.environ.get("CL_SDD_BASE_URL")


@pytest.fixture(autouse=True)
def _need_app():
    if not BASE:
        pytest.skip("CL_SDD_BASE_URL not set")


def call(path, headers=None, method="GET"):
    u = urllib.parse.urlsplit(BASE)
    c = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
    try:
        c.request(method, path, headers=headers or {})
        r = c.getresponse()
        return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()
    finally:
        c.close()


def check(path, expected, headers=None):
    status, hdrs, body = call(path, headers)
    assert status == 200, (path, status, body)
    assert hdrs["content-type"].split(";")[0].strip() == "application/json"
    assert json.loads(body) == expected
    return body


HEADER_VARIANTS = [
    {},
    {"X-User-Id": "u-emp-01"},
    {"X-User-Id": "no-such-user"},
    {"X-User-Id": ""},
    {"X-User-Id": " u-emp-01 "},
    {"X-User-Id": "U-EMP-01"},
    {"X-User-Id": "x" * 5000},
    {"X-User-Id": "ünï"},
]


@pytest.mark.parametrize("h", HEADER_VARIANTS)
def test_SPEC_000_AC1_health_any_x_user_id(h):
    """SPEC-000-AC1: /health ignores X-User-Id (valid, unknown, empty, odd)."""
    check("/health", {"status": "ok"}, h)


@pytest.mark.parametrize("h", HEADER_VARIANTS)
def test_SPEC_000_AC2_ping_any_x_user_id(h):
    """SPEC-000-AC2: /ping ignores X-User-Id (valid, unknown, empty, odd)."""
    check("/ping", {"pong": True}, h)


def test_SPEC_000_AC1_health_body_exact_keys_and_type():
    """SPEC-000-AC1: body has exactly one key, status == 'ok' string."""
    body = json.loads(check("/health", {"status": "ok"}))
    assert list(body) == ["status"] and body["status"] == "ok"


def test_SPEC_000_AC1_health_query_string_harmless():
    """SPEC-000-AC1: query string on /health does not change result."""
    check("/health?status=bad&x=1", {"status": "ok"})


def test_SPEC_000_AC2_pong_is_json_boolean_not_string():
    """SPEC-000-AC2: pong is the JSON literal true (not "true", 1, or 'True')."""
    status, _, body = call("/ping")
    assert status == 200
    parsed = json.loads(body)
    assert parsed["pong"] is True
    assert type(parsed["pong"]) is bool
    assert b'"true"' not in body and b"True" not in body


@pytest.mark.parametrize(
    "qs",
    [
        "?",
        "?x=1",
        "?pong=false",
        "?pong=",
        "?a=1&a=2",
        "?x=%00",
        "?x=%ff%fe",
        "?" + "a=b&" * 500,
        "?X-User-Id=u-emp-01",
        "?=",
        "?%",
    ],
)
def test_SPEC_000_AC2_ping_query_string_ignored(qs):
    """SPEC-000-AC2: any query string on /ping is ignored."""
    check("/ping" + qs, {"pong": True})


def test_SPEC_000_AC2_ping_query_and_header_combined():
    """SPEC-000-AC2: query string plus bad X-User-Id together."""
    check("/ping?pong=false", {"pong": True}, {"X-User-Id": "nobody"})


def test_SPEC_000_AC1_AC2_repeatable_and_stateless():
    """SPEC-000-AC1/AC2: 50 alternating calls give identical constant bodies."""
    bodies_h, bodies_p = set(), set()
    for _ in range(50):
        bodies_h.add(call("/health")[2])
        bodies_p.add(call("/ping")[2])
    assert len(bodies_h) == 1 and len(bodies_p) == 1


def test_SPEC_000_AC1_AC2_keepalive_connection_reuse():
    """SPEC-000-AC1/AC2: both endpoints answer on one persistent HTTP/1.1 connection."""
    u = urllib.parse.urlsplit(BASE)
    c = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
    try:
        for path, exp in [("/health", {"status": "ok"}), ("/ping", {"pong": True})] * 3:
            c.request("GET", path)
            r = c.getresponse()
            assert r.status == 200
            assert json.loads(r.read()) == exp
    finally:
        c.close()


def test_SPEC_000_AC1_AC2_head_does_not_error_5xx():
    """SPEC-000-AC1/AC2: unspecified method (HEAD) must not crash the server (<500)."""
    for p in ("/health", "/ping"):
        status, _, _ = call(p, method="HEAD")
        assert status < 500


def test_SPEC_000_AC1_AC2_post_does_not_5xx_and_service_survives():
    """SPEC-000-AC1/AC2: unspecified POST is not a 5xx; endpoints still fine after."""
    for p in ("/health", "/ping"):
        status, _, _ = call(p, method="POST")
        assert status < 500
    check("/health", {"status": "ok"})
    check("/ping", {"pong": True})


def test_SPEC_000_AC1_AC2_endpoints_do_not_cross():
    """SPEC-000-AC1/AC2: /health never returns pong, /ping never returns status."""
    assert b"pong" not in call("/health")[2]
    assert b"status" not in call("/ping")[2]
