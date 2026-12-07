"""Shared fixtures and helpers for the black-box expense-service tests.

Only REFEREE_BASE_URL is read from the environment. Every test creates its own
data; nothing here assumes an empty database or particular ids.
"""

import os
import re

import httpx
import pytest


MONEY_RE = re.compile(r"^(0|[1-9][0-9]{0,8})\.[0-9]{2}$")
TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?Z$")


def pytest_configure(config):
    config.addinivalue_line("markers", "spec(id): the spec whose acceptance criterion the test checks")
    config.addinivalue_line("markers", "ac(id): the acceptance criterion the test checks")
    config.addinivalue_line(
        "markers", "superseded_by(id): a later spec whose contract changes this test's expected result"
    )


class Api:
    """Thin wrapper around an httpx client with one method per contract endpoint."""

    def __init__(self, client: httpx.Client):
        self.client = client

    @staticmethod
    def h(user):
        return {} if user is None else {"X-User-Id": user}

    # --- requests -----------------------------------------------------------
    def submit(self, user, amount="10.00", currency="USD", category="other",
               description="test expense", **extra):
        body = {"amount": amount, "currency": currency, "category": category,
                "description": description}
        body.update(extra)
        return self.client.post("/expenses", json=body, headers=self.h(user))

    def submit_ok(self, user, amount="10.00", currency="USD", category="other",
                  description="test expense"):
        r = self.submit(user, amount, currency, category, description)
        assert r.status_code == 201, r.text
        return r.json()

    def post_raw(self, path, user, content=None, json=None):
        if json is not None:
            return self.client.post(path, json=json, headers=self.h(user))
        return self.client.post(path, content=content, headers=self.h(user))

    def list(self, user):
        return self.client.get("/expenses", headers=self.h(user))

    def get(self, eid, user):
        return self.client.get(f"/expenses/{eid}", headers=self.h(user))

    def audit(self, eid, user):
        return self.client.get(f"/expenses/{eid}/audit", headers=self.h(user))

    def approve(self, eid, user):
        return self.client.post(f"/expenses/{eid}/approve", headers=self.h(user))

    def reject(self, eid, user, reason="not acceptable"):
        return self.client.post(f"/expenses/{eid}/reject", json={"reason": reason},
                                headers=self.h(user))

    def approvals(self, user):
        return self.client.get("/approvals", headers=self.h(user))

    # --- helpers ------------------------------------------------------------
    def list_ids(self, user):
        r = self.list(user)
        assert r.status_code == 200, r.text
        return [e["id"] for e in r.json()["items"]]

    def snapshot(self, eid, user):
        """Expense object and history as seen by `user` (must be able to see it)."""
        g = self.get(eid, user)
        a = self.audit(eid, user)
        assert g.status_code == 200, g.text
        assert a.status_code == 200, a.text
        return g.json(), a.json()

    def events(self, eid, user):
        r = self.audit(eid, user)
        assert r.status_code == 200, r.text
        return r.json()["items"]

    @staticmethod
    def err(resp, status, code, field=None):
        assert_error(resp, status, code, field)

    money_re = MONEY_RE
    timestamp_re = TIMESTAMP_RE


def assert_error(resp, status, code, field=None):
    assert resp.status_code == status, resp.text
    body = resp.json()
    assert set(body.keys()) == {"error"}, body
    err = body["error"]
    assert err["code"] == code, body
    assert isinstance(err["message"], str), body
    assert "field" in err, body
    assert err["field"] == field, body


@pytest.fixture(scope="session")
def client():
    base_url = os.environ["REFEREE_BASE_URL"]
    with httpx.Client(base_url=base_url, timeout=15.0) as c:
        yield c


@pytest.fixture
def api(client):
    return Api(client)
