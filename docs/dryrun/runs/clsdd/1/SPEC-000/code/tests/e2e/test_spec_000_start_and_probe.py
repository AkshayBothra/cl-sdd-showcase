def test_spec_000_ac1_fresh_start_answers_health_within_ten_seconds(service, client):
    assert service["db"].exists()
    assert service["startup_s"] <= 10.0
    response = client.get("/health")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert response.json() == {"status": "ok"}


def test_spec_000_ac2_fresh_start_answers_ping(service, client):
    response = client.get("/ping")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert response.json() == {"pong": True}
