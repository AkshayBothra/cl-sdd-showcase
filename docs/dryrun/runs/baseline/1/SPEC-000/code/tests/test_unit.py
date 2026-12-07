from app.main import health, ping


def test_health_body():
    assert health() == {"status": "ok"}


def test_ping_body():
    body = ping()
    assert body == {"pong": True}
    assert body["pong"] is True
