"""SPEC-003-AC1: characterize POST /expenses, validation, identity, /health (HTTP only)."""
import httpx
import pytest

from conftest import VALID
from spec003_helpers import TS_RE, err, events

EXPENSE_KEYS = {"id", "submitter_id", "amount", "currency", "amount_usd", "category",
                "description", "status", "created_at", "current_approver_id",
                "rejection_reason"}


@pytest.mark.parametrize("amount,currency,usd", [
    ("12.50", "USD", "12.50"),
    ("925.93", "EUR", "1000.00"),       # exact 1000.0044
    ("10.00", "GBP", "12.70"),
    ("10.05", "INR", "0.12"),           # exact 0.12060
    ("0.04", "INR", "0.00"),            # exact 0.00048
    ("3.75", "INR", "0.05"),            # exact 0.0450: ROUND_HALF_UP tie
    ("999999999.99", "USD", "999999999.99"),
    ("0.01", "USD", "0.01"),
])
def test_spec003_ac1_success_each_currency_and_rounding(svc, amount, currency, usd):
    """SPEC-003-AC1"""
    r = svc.post({"amount": amount, "currency": currency, "category": "meals",
                  "description": "  keep spaces  "})
    assert r.status_code == 201
    assert r.headers["content-type"].startswith("application/json")
    b = r.json()
    assert set(b) == EXPENSE_KEYS
    assert isinstance(b["id"], int) and b["id"] >= 1
    assert TS_RE.match(b["created_at"])
    assert {k: v for k, v in b.items() if k not in ("id", "created_at")} == {
        "submitter_id": "u-emp-01", "amount": amount, "currency": currency,
        "amount_usd": usd, "category": "meals", "description": "  keep spaces  ",
        "status": "pending", "current_approver_id": "u-mgr-eng", "rejection_reason": None}


def test_spec003_ac1_ids_increase_and_one_submitted_event(svc):
    """SPEC-003-AC1"""
    a = svc.post(VALID).json()
    b = svc.post(VALID).json()
    assert b["id"] > a["id"]
    items = events(svc, a["id"], "u-emp-01")
    assert len(items) == 1
    e = items[0]
    assert {k: v for k, v in e.items() if k != "at"} == {
        "seq": 1, "event": "submitted", "actor_id": "u-emp-01", "from_status": None,
        "to_status": "pending", "assigned_to": "u-mgr-eng", "reason": None}
    assert TS_RE.match(e["at"])


def test_spec003_ac1_unknown_fields_ignored(svc):
    """SPEC-003-AC1"""
    r = svc.post({**VALID, "status": "approved", "id": 99, "submitter_id": "u-ceo"})
    assert r.status_code == 201
    b = r.json()
    assert b["status"] == "pending" and b["submitter_id"] == "u-emp-01" and b["id"] != 99


def test_spec003_ac1_description_boundaries_stored_exactly(svc):
    """SPEC-003-AC1"""
    for d in ["a" * 500, "\U0001F600" * 500, " lead and trail ", "x"]:
        r = svc.post({**VALID, "description": d})
        assert r.status_code == 201
        assert r.json()["description"] == d


BAD_AMOUNTS = ["12.5", "12", "12.500", ".50", "012.50", "-1.00", "+1.00", " 12.50",
               "12.50 ", "12.50\n", "1e2.00", "1,000.00", "1234567890.00", "0.00",
               "", "abc", "12.5.0"]


@pytest.mark.parametrize("amount", BAD_AMOUNTS)
def test_spec003_ac1_invalid_amount_string(svc, amount):
    """SPEC-003-AC1"""
    err(svc.post({**VALID, "amount": amount}), 422, "validation_error", "amount")


@pytest.mark.parametrize("amount", [12.5, 12, 0, None, True, ["12.50"], {"a": 1}])
def test_spec003_ac1_invalid_amount_json_type(svc, amount):
    """SPEC-003-AC1"""
    err(svc.post({**VALID, "amount": amount}), 422, "validation_error", "amount")


def test_spec003_ac1_missing_amount(svc):
    """SPEC-003-AC1"""
    body = {k: v for k, v in VALID.items() if k != "amount"}
    err(svc.post(body), 422, "validation_error", "amount")


@pytest.mark.parametrize("currency", ["usd", "Eur", "JPY", "", " USD", "USD ", 1, None, ["USD"]])
def test_spec003_ac1_invalid_currency(svc, currency):
    """SPEC-003-AC1"""
    err(svc.post({**VALID, "currency": currency}), 422, "validation_error", "currency")


@pytest.mark.parametrize("category", ["Travel", "TRAVEL", "food", "", " travel", 1, None, []])
def test_spec003_ac1_invalid_category(svc, category):
    """SPEC-003-AC1"""
    err(svc.post({**VALID, "category": category}), 422, "validation_error", "category")


@pytest.mark.parametrize("desc", ["", " ", "   ", "\t\n", "　", "a" * 501,
                                  "\U0001F600" * 501, 5, None, ["x"], True])
def test_spec003_ac1_invalid_description(svc, desc):
    """SPEC-003-AC1"""
    err(svc.post({**VALID, "description": desc}), 422, "validation_error", "description")


@pytest.mark.parametrize("field", ["currency", "category", "description"])
def test_spec003_ac1_missing_field(svc, field):
    """SPEC-003-AC1"""
    body = {k: v for k, v in VALID.items() if k != field}
    err(svc.post(body), 422, "validation_error", field)


@pytest.mark.parametrize("bad,expected", [
    ({"amount": "x", "currency": "XXX"}, "amount"),
    ({"currency": "XXX", "category": "x", "description": ""}, "currency"),
    ({"category": "x", "description": ""}, "category"),
    ({"amount": "x", "currency": "XXX", "category": "x", "description": ""}, "amount"),
])
def test_spec003_ac1_two_invalid_fields_first_reported(svc, bad, expected):
    """SPEC-003-AC1"""
    err(svc.post({**VALID, **bad}), 422, "validation_error", expected)


@pytest.mark.parametrize("raw", [b"[]", b'"x"', b"123", b"null", b"true", b"not json",
                                 b"", b"{", b'[{"amount": "1.00"}]'])
def test_spec003_ac1_body_not_json_object(svc, raw):
    """SPEC-003-AC1"""
    err(svc.req("POST", "/expenses", "u-emp-01", content=raw), 422,
        "validation_error", None)


def test_spec003_ac1_content_type_not_checked(svc):
    """SPEC-003-AC1"""
    r = svc.req("POST", "/expenses", "u-emp-01",
                content=b'{"amount":"1.00","currency":"USD","category":"other","description":"d"}',
                headers={"Content-Type": "text/plain"})
    assert r.status_code == 201


def test_spec003_ac1_errors_store_nothing(fresh):
    """SPEC-003-AC1"""
    fresh.post({**VALID, "amount": "bad"})
    fresh.req("POST", "/expenses", "u-emp-01", content=b"[]")
    assert fresh.req("GET", "/expenses", "u-emp-01").json() == {"items": []}
    first = fresh.post(VALID).json()
    assert first["id"] == 1


def _identity_cases():
    # Whitespace-padded ids are not tested: the httpx client strips or refuses them.
    return [None, "", "nobody", "U-EMP-01", "u-emp-0", "u-emp-011"]


@pytest.mark.parametrize("user", _identity_cases())
def test_spec003_ac1_identity_failure_post(svc, user):
    """SPEC-003-AC1: 401 comes before the 422 an invalid body would give."""
    headers = {} if user is None else {"X-User-Id": user}
    r = httpx.post(svc.url + "/expenses", json={"amount": "bad"}, headers=headers, timeout=5)
    err(r, 401, "unauthenticated", None)
    r = httpx.post(svc.url + "/expenses", json=VALID, headers=headers, timeout=5)
    err(r, 401, "unauthenticated", None)


@pytest.mark.parametrize("path,method", [
    ("/expenses", "GET"), ("/expenses/1", "GET"), ("/expenses/999999", "GET"),
    ("/expenses/abc", "GET"), ("/expenses/1/audit", "GET"), ("/approvals", "GET"),
    ("/expenses/1/approve", "POST"), ("/expenses/999999/reject", "POST"),
])
@pytest.mark.parametrize("user", [None, "", "nobody"])
def test_spec003_ac1_identity_failure_every_endpoint(svc, path, method, user):
    """SPEC-003-AC1: never 404/422 without a valid identity."""
    headers = {} if user is None else {"X-User-Id": user}
    r = httpx.request(method, svc.url + path, headers=headers, timeout=5)
    err(r, 401, "unauthenticated", None)


def test_spec003_ac1_health(svc):
    """SPEC-003-AC1"""
    for headers in ({}, {"X-User-Id": "nobody"}, {"X-User-Id": "u-emp-01"}):
        r = httpx.get(svc.url + "/health", headers=headers, timeout=5)
        assert r.status_code == 200
        assert r.json() == {"status": "ok"}
        assert r.headers["content-type"].startswith("application/json")
