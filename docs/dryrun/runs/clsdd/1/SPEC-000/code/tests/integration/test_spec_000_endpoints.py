import pytest


@pytest.mark.parametrize("headers", [{}, {"X-User-Id": "u-emp-01"}, {"X-User-Id": "no-such-user"},
                                     {"X-User-Id": ""}])
def test_spec_000_ac1_health_returns_ok_regardless_of_identity_header(client, headers):
    response = client.get("/health", headers=headers)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert response.json() == {"status": "ok"}


@pytest.mark.parametrize("headers", [{}, {"X-User-Id": "u-emp-01"}, {"X-User-Id": "no-such-user"},
                                     {"X-User-Id": ""}])
def test_spec_000_ac2_ping_returns_pong_regardless_of_identity_header(client, headers):
    response = client.get("/ping", headers=headers)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert response.json() == {"pong": True}
    assert response.json()["pong"] is True


@pytest.mark.parametrize("query", ["?x=1", "?pong=false", "?a=1&a=2", "?"])
def test_spec_000_ac2_ping_ignores_query_string(client, query):
    response = client.get("/ping" + query)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert response.json() == {"pong": True}


def test_spec_000_ac2_ping_body_is_json_boolean_not_string(client):
    response = client.get("/ping")
    assert response.json() != {"pong": "true"}
    assert response.text.replace(" ", "") == '{"pong":true}'
