import json

JSON_CONTENT_TYPE = "application/json"


def health():
    return 200, {"status": "ok"}


def ping():
    return 200, {"pong": True}


ROUTES = {
    ("GET", "/health"): health,
    ("GET", "/ping"): ping,
}


def dispatch(method, path):
    """Return (status, body_bytes) for a request, or None when the route is outside the contract."""
    handler = ROUTES.get((method, path))
    if handler is None:
        return None
    status, body = handler()
    return status, json.dumps(body).encode("utf-8")
