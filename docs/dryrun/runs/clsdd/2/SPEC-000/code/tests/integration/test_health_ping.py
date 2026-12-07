import json

import pytest

HEADER_CASES = [
    {},
    {"X-User-Id": "u-emp-01"},
    {"X-User-Id": "no-such-user"},
    {"X-User-Id": ""},
]


@pytest.mark.parametrize("headers", HEADER_CASES)
def test_SPEC_000_AC1_health_over_http(client, headers):
    status, ctype, body = client.get("/health", headers)
    assert status == 200
    assert ctype == "application/json"
    assert json.loads(body) == {"status": "ok"}


@pytest.mark.parametrize("headers", HEADER_CASES)
def test_SPEC_000_AC2_ping_over_http(client, headers):
    status, ctype, body = client.get("/ping", headers)
    assert status == 200
    assert ctype == "application/json"
    parsed = json.loads(body)
    assert parsed == {"pong": True}
    assert parsed["pong"] is True


@pytest.mark.parametrize("query", ["?x=1", "?pong=false", "?"])
def test_SPEC_000_AC2_ping_ignores_query_string(client, query):
    status, ctype, body = client.get("/ping" + query, {"X-User-Id": "u-emp-01"})
    assert status == 200
    assert ctype == "application/json"
    assert json.loads(body) == {"pong": True}


def test_SPEC_000_AC2_ping_pong_is_not_string(client):
    _, _, body = client.get("/ping")
    assert json.loads(body) != {"pong": "true"}
