import httpx
import pytest

HEADERS = [
    {},
    {"X-User-Id": "u-emp-01"},
    {"X-User-Id": "no-such-user"},
    {"X-User-Id": ""},
]


def _check_json(r, expected):
    assert r.status_code == 200
    assert r.headers["content-type"].split(";")[0].strip() == "application/json"
    assert r.json() == expected


@pytest.mark.parametrize("headers", HEADERS)
def test_health(base_url, headers):
    _check_json(httpx.get(base_url + "/health", headers=headers), {"status": "ok"})


@pytest.mark.parametrize("headers", HEADERS)
def test_ping(base_url, headers):
    r = httpx.get(base_url + "/ping", headers=headers)
    _check_json(r, {"pong": True})
    assert r.json()["pong"] is True
    assert r.json() != {"pong": "true"}


@pytest.mark.parametrize("query", ["?x=1", "?pong=false", "?a=b&a=c", "?"])
def test_ping_query_ignored(base_url, query):
    _check_json(httpx.get(base_url + "/ping" + query), {"pong": True})
