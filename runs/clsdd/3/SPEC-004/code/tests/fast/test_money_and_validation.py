"""Fast tests: money, conversion, validation, service logic in-process."""
import json
import os
import tempfile

import pytest

from app import money
from app.server import ApiError, Service, validate_body
from app.store import Store

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
with open(os.path.join(ROOT, "seed", "org.json"), encoding="utf-8") as _f:
    SEED = json.load(_f)
USERS = {u["id"]: u for u in SEED["users"]}


@pytest.fixture
def svc(tmp_path):
    return Service(Store(str(tmp_path / "t.db")), USERS, SEED["fx_to_usd"])


def post(svc, user, body):
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    return svc.handle("POST", "/expenses", {"X-User-Id": user}, raw)


def get(svc, user, path):
    return svc.handle("GET", path, {"X-User-Id": user} if user is not None else {}, b"")


VALID = {"amount": "925.93", "currency": "EUR", "category": "travel", "description": "Train"}


def err(fn, *a):
    with pytest.raises(ApiError) as e:
        fn(*a)
    return e.value


def test_SPEC_001_AC1_conversion_rounding():
    assert money.amount_usd("925.93", "1.0800") == "1000.00"
    assert money.amount_usd("10.05", "0.0120") == "0.12"
    assert money.amount_usd("0.04", "0.0120") == "0.00"
    assert money.amount_usd("0.01", "1") == "0.01"
    assert money.amount_usd("999999999.99", "1.2700") == "1269999999.99"


def test_SPEC_001_AC1_create_returns_expense(svc):
    status, e = post(svc, "u-emp-01", VALID)
    assert status == 201
    assert e["id"] == 1 and e["status"] == "pending" and e["submitter_id"] == "u-emp-01"
    assert e["amount_usd"] == "1000.00"
    _, e2 = post(svc, "u-emp-02", VALID)
    assert e2["id"] > e["id"]


@pytest.mark.parametrize("amount", ["0.00", "-1.00", "1", "1.5", "1.505", "01.00", " 1.00",
                                    "1e2", "1000000000.00", 12.5, None, "12.50\n", "1.00 ", ""])
def test_SPEC_001_AC2_invalid_amounts(svc, amount):
    e = err(post, svc, "u-emp-01", dict(VALID, amount=amount))
    assert (e.status, e.code, e.field) == (422, "validation_error", "amount")
    assert get(svc, "u-emp-01", "/expenses")[1] == {"items": []}


def test_SPEC_001_AC2_missing_amount_and_boundaries(svc):
    body = dict(VALID)
    del body["amount"]
    assert err(post, svc, "u-emp-01", body).field == "amount"
    assert post(svc, "u-emp-01", dict(VALID, amount="0.01", currency="USD"))[0] == 201
    assert post(svc, "u-emp-01", dict(VALID, amount="999999999.99"))[0] == 201


@pytest.mark.parametrize("field,value", [
    ("currency", "usd"), ("currency", "JPY"), ("currency", ""), ("currency", None),
    ("category", "Travel"), ("category", "food"), ("category", None),
    ("description", ""), ("description", "   "), ("description", "x" * 501),
    ("description", 5), ("description", None),
])
def test_SPEC_001_AC3_invalid_fields(svc, field, value):
    e = err(post, svc, "u-emp-01", dict(VALID, **{field: value}))
    assert (e.status, e.code, e.field) == (422, "validation_error", field)
    assert get(svc, "u-emp-01", "/expenses")[1] == {"items": []}


def test_SPEC_001_AC3_missing_fields(svc):
    for f in ("currency", "category", "description"):
        body = dict(VALID)
        del body[f]
        assert err(post, svc, "u-emp-01", body).field == f


def test_SPEC_001_AC3_first_invalid_wins():
    bad = {"amount": "x", "currency": "x", "category": "x", "description": ""}
    assert err(validate_body, bad).field == "amount"
    del bad["amount"]
    bad["amount"] = "1.00"
    assert err(validate_body, bad).field == "currency"
    bad["currency"] = "USD"
    assert err(validate_body, bad).field == "category"
    bad["category"] = "meals"
    assert err(validate_body, bad).field == "description"


@pytest.mark.parametrize("raw", [b"[]", b'"text"', b"not json", b"", b"\xff\xfe", b"null"])
def test_SPEC_001_AC3_non_object_body(svc, raw):
    e = err(post, svc, "u-emp-01", raw)
    assert (e.status, e.code, e.field) == (422, "validation_error", None)


def test_SPEC_001_AC3_description_length_and_extras(svc):
    assert post(svc, "u-emp-01", dict(VALID, description="é" * 500, extra=1))[0] == 201
    assert err(post, svc, "u-emp-01", dict(VALID, description="é" * 501)).field == "description"
    s, e = post(svc, "u-emp-01", dict(VALID, description="  padded  "))
    assert e["description"] == "  padded  "


@pytest.mark.parametrize("user", [None, "", "U-EMP-01", " u-emp-01", "u-emp-01 ", "nobody"])
def test_SPEC_001_AC4_unauthenticated(svc, user):
    h = {} if user is None else {"X-User-Id": user}
    for method, path, body in [("POST", "/expenses", b"garbage"), ("GET", "/expenses", b""),
                               ("GET", "/expenses/999", b""), ("GET", "/expenses/1/audit", b"")]:
        e = err(svc.handle, method, path, h, body)
        assert (e.status, e.code, e.field) == (401, "unauthenticated", None)


def test_SPEC_001_AC4_health_needs_no_header(svc):
    assert svc.handle("GET", "/health", {}, b"") == (200, {"status": "ok"})


def test_SPEC_001_AC5_list_scoped_and_ordered(svc):
    post(svc, "u-emp-01", VALID)
    post(svc, "u-emp-02", VALID)
    post(svc, "u-emp-01", VALID)
    ids = [e["id"] for e in get(svc, "u-emp-01", "/expenses")[1]["items"]]
    assert ids == [1, 3]
    assert [e["id"] for e in get(svc, "u-emp-02", "/expenses")[1]["items"]] == [2]
    assert get(svc, "u-emp-03", "/expenses") == (200, {"items": []})


def test_SPEC_001_AC6_read_and_404(svc):
    _, created = post(svc, "u-emp-01", VALID)
    assert get(svc, "u-emp-01", "/expenses/1") == (200, created)
    for user, path in [("u-emp-02", "/expenses/1"), ("u-emp-01", "/expenses/2"),
                       ("u-emp-01", "/expenses/abc"), ("u-emp-01", "/expenses/0"),
                       ("u-emp-01", "/expenses/07"), ("u-emp-01", "/expenses/1.0"),
                       ("u-emp-01", "/expenses/99999999999999999999999")]:
        e = err(get, svc, user, path)
        assert (e.status, e.code, e.field) == (404, "not_found", None)


def test_SPEC_001_AC7_audit(svc):
    _, created = post(svc, "u-emp-01", VALID)
    err(post, svc, "u-emp-01", dict(VALID, amount="bad"))
    status, body = get(svc, "u-emp-01", "/expenses/1/audit")
    assert status == 200 and len(body["items"]) == 1
    ev = body["items"][0]
    assert {k: v for k, v in ev.items() if k != "at"} == {
        "seq": 1, "event": "submitted", "actor_id": "u-emp-01",
        "from_status": None, "to_status": "pending",
        "assigned_to": "u-mgr-eng", "reason": None}  # fields added by SPEC-002 delta D7
    assert ev["at"] == created["created_at"]
    assert err(get, svc, "u-emp-02", "/expenses/1/audit").code == "not_found"
    assert err(get, svc, "u-emp-01", "/expenses/2/audit").code == "not_found"


def test_SPEC_001_AC3_deep_nesting_is_422(svc):
    e = err(post, svc, "u-emp-01", b"[" * 100000)
    assert (e.status, e.code, e.field) == (422, "validation_error", None)


def test_SPEC_001_AC3_lone_surrogate_description_is_422(svc):
    raw = rb'{"amount":"1.00","currency":"USD","category":"other","description":"\ud800"}'
    e = err(post, svc, "u-emp-01", raw)
    assert (e.status, e.field) == (422, "description")
