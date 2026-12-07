import json

from app.main import health, ping


def test_spec_000_ac1_health_handler_body_is_status_ok():
    response = health()
    assert response.status_code == 200
    assert response.media_type == "application/json"
    assert json.loads(response.body) == {"status": "ok"}


def test_spec_000_ac2_ping_handler_body_is_pong_true_boolean():
    response = ping()
    assert response.status_code == 200
    assert response.media_type == "application/json"
    body = json.loads(response.body)
    assert body == {"pong": True}
    assert body["pong"] is True


def test_spec_000_ac2_ping_handler_body_is_not_string_true():
    body = json.loads(ping().body)
    assert body != {"pong": "true"}
    assert not isinstance(body["pong"], str)
