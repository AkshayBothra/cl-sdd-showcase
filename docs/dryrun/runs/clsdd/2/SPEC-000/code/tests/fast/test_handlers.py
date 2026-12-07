import json

from app.handlers import dispatch


def _call(path):
    status, body = dispatch("GET", path)
    return status, body, json.loads(body)


def test_SPEC_000_AC1_health_handler_body():
    status, raw, parsed = _call("/health")
    assert status == 200
    assert parsed == {"status": "ok"}
    assert raw == b'{"status": "ok"}'


def test_SPEC_000_AC2_ping_handler_body_is_json_boolean():
    status, raw, parsed = _call("/ping")
    assert status == 200
    assert parsed == {"pong": True}
    assert parsed["pong"] is True


def test_SPEC_000_AC2_ping_handler_body_is_not_string_true():
    _, _, parsed = _call("/ping")
    assert parsed != {"pong": "true"}
    assert not isinstance(parsed["pong"], str)
