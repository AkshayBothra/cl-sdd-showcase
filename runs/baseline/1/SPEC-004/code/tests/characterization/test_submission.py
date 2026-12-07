"""Locks SPEC-001 AC1-AC4 (contracts/api.md sections 2, 4, 5, 6, 7)."""
import re

import pytest

from conftest import TS_RE

EXPENSE_KEYS = {"id", "submitter_id", "amount", "currency", "amount_usd", "category", "description",
                "status", "created_at", "current_approver_id", "rejection_reason",
                "approvals_required", "approvals"}


def check_err(resp, status, code, field):
    st, b = resp
    assert st == status
    assert set(b) == {"error"}
    assert set(b["error"]) == {"code", "message", "field"}
    assert b["error"]["code"] == code
    assert b["error"]["field"] == field
    assert isinstance(b["error"]["message"], str)


def test_health(svc):
    assert svc.req("GET", "/health") == (200, {"status": "ok"})
    assert svc.req("GET", "/health", "nobody") == (200, {"status": "ok"})


def test_submit_success_shape(svc):
    st, b = svc.req("POST", "/expenses", "u-emp-01",
                    {"amount": "925.93", "currency": "EUR", "category": "travel", "description": "Train to Lyon"})
    assert st == 201
    assert set(b) == EXPENSE_KEYS
    assert b["id"] == 1 and isinstance(b["id"], int)
    assert b["submitter_id"] == "u-emp-01"
    assert b["amount"] == "925.93" and b["currency"] == "EUR"
    assert b["amount_usd"] == "1000.00"
    assert b["category"] == "travel" and b["description"] == "Train to Lyon"
    assert b["status"] == "pending"
    assert b["current_approver_id"] == "u-mgr-eng"
    assert b["rejection_reason"] is None
    assert b["approvals_required"] == 2 and b["approvals"] == []   # SPEC-004
    assert re.match(TS_RE, b["created_at"])


def test_submit_ids_increase(svc):
    assert [svc.new()["id"] for _ in range(3)] == [1, 2, 3]


@pytest.mark.parametrize("amount,cur,usd", [
    ("1.00", "USD", "1.00"),
    ("925.93", "EUR", "1000.00"),
    ("10.00", "GBP", "12.70"),
    ("10.05", "INR", "0.12"),
    ("0.04", "INR", "0.00"),
    ("0.50", "INR", "0.01"),      # exact 0.006
    ("0.50", "GBP", "0.64"),      # exact 0.635 rounds half up
    ("0.05", "EUR", "0.05"),      # exact 0.054
    ("100.00", "EUR", "108.00"),
    ("999999999.99", "USD", "999999999.99"),
])
def test_amount_usd_rounding(svc, amount, cur, usd):
    b = svc.new(amount=amount, currency=cur)
    assert b["amount"] == amount and b["currency"] == cur
    assert b["amount_usd"] == usd
    assert svc.get("u-emp-01", b["id"])[1]["amount_usd"] == usd


@pytest.mark.parametrize("cat", ["travel", "meals", "lodging", "supplies", "software", "other"])
def test_all_categories_accepted(svc, cat):
    assert svc.new(category=cat)["category"] == cat


def test_description_stored_exactly(svc):
    d = "  padded é中\U0001F600 text \n"
    assert svc.new(description=d)["description"] == d
    assert svc.new(description="x" * 500)["description"] == "x" * 500
    assert svc.new(description="\U0001F600" * 500)["description"] == "\U0001F600" * 500
    assert svc.new(description=" a")["description"] == " a"


def test_extra_fields_ignored(svc):
    b = svc.new(status="approved", id=99, submitter_id="u-ceo", extra=1)
    assert b["status"] == "pending" and b["id"] == 1 and b["submitter_id"] == "u-emp-01"


def test_content_type_not_checked(svc):
    st, b = svc.req("POST", "/expenses", "u-emp-01",
                    raw=b'{"amount":"1.00","currency":"USD","category":"meals","description":"d"}',
                    headers={"Content-Type": "text/plain"})
    assert st == 201 and b["category"] == "meals"


@pytest.mark.parametrize("amount", [
    "12.5", "12", "12.500", ".50", "-1.00", "+1.00", "01.00", "1e2", "1,00", " 1.00", "1.00 ", "1.00\n",
    "1234567890.00", "", "abc", "0.00", "0.000", "１.00",
])
def test_invalid_amount_strings(svc, amount):
    check_err(svc.submit(amount=amount), 422, "validation_error", "amount")


@pytest.mark.parametrize("amount", [12.5, 12, 0, None, True, ["1.00"], {"a": 1}])
def test_invalid_amount_types(svc, amount):
    check_err(svc.submit(amount=amount), 422, "validation_error", "amount")


def test_amount_missing(svc):
    body = {"currency": "USD", "category": "meals", "description": "d"}
    check_err(svc.req("POST", "/expenses", "u-emp-01", body), 422, "validation_error", "amount")


def test_amount_boundaries(svc):
    check_err(svc.submit(amount="0.00"), 422, "validation_error", "amount")
    assert svc.new(amount="0.01")["amount_usd"] == "0.01"


@pytest.mark.parametrize("cur", ["usd", "Usd", "JPY", "", " USD", "USD ", "EURO", 1, None, ["USD"], True])
def test_invalid_currency(svc, cur):
    check_err(svc.submit(currency=cur), 422, "validation_error", "currency")


def test_currency_missing(svc):
    body = {"amount": "1.00", "category": "meals", "description": "d"}
    check_err(svc.req("POST", "/expenses", "u-emp-01", body), 422, "validation_error", "currency")


@pytest.mark.parametrize("cat", ["Travel", "TRAVEL", "food", "", " travel", "travel ", 1, None, ["travel"]])
def test_invalid_category(svc, cat):
    check_err(svc.submit(category=cat), 422, "validation_error", "category")


def test_category_missing(svc):
    body = {"amount": "1.00", "currency": "USD", "description": "d"}
    check_err(svc.req("POST", "/expenses", "u-emp-01", body), 422, "validation_error", "category")


@pytest.mark.parametrize("desc", ["", " ", "   ", "\t\n", " ", "  　", "x" * 501,
                                  "\U0001F600" * 501, 5, None, ["a"], {"a": "b"}, True])
def test_invalid_description(svc, desc):
    check_err(svc.submit(description=desc), 422, "validation_error", "description")


def test_description_missing(svc):
    body = {"amount": "1.00", "currency": "USD", "category": "meals"}
    check_err(svc.req("POST", "/expenses", "u-emp-01", body), 422, "validation_error", "description")


def test_first_invalid_field_reported(svc):
    check_err(svc.submit(amount="x", currency="x", category="x", description=""), 422, "validation_error", "amount")
    check_err(svc.submit(currency="x", category="x", description=""), 422, "validation_error", "currency")
    check_err(svc.submit(category="x", description=""), 422, "validation_error", "category")
    check_err(svc.submit(description=""), 422, "validation_error", "description")


@pytest.mark.parametrize("raw", [b"", b"not json", b"{", b"[]", b"[1]", b'"s"', b"1", b"null", b"true",
                                 b"\xff\xfe"])
def test_body_not_json_object(svc, raw):
    check_err(svc.req("POST", "/expenses", "u-emp-01", raw=raw), 422, "validation_error", None)


def test_empty_object_reports_amount(svc):
    check_err(svc.req("POST", "/expenses", "u-emp-01", raw=b"{}"), 422, "validation_error", "amount")


def test_failed_submission_stores_nothing(svc):
    svc.submit(amount="bad")
    svc.req("POST", "/expenses", "u-emp-01", raw=b"[]")
    assert svc.req("GET", "/expenses", "u-emp-01") == (200, {"items": []})
    assert svc.new()["id"] == 1
    assert len(svc.audit("u-emp-01", 1)[1]["items"]) == 1


@pytest.mark.parametrize("method,path", [
    ("GET", "/expenses"), ("POST", "/expenses"), ("GET", "/expenses/1"), ("GET", "/expenses/1/audit"),
    ("GET", "/expenses/999"), ("GET", "/expenses/abc"), ("POST", "/expenses/1/approve"),
    ("POST", "/expenses/1/reject"), ("GET", "/approvals"),
])
def test_missing_identity_is_401_everywhere(svc, method, path):
    svc.new()
    check_err(svc.req(method, path), 401, "unauthenticated", None)


@pytest.mark.parametrize("uid", ["", "nobody", "U-EMP-01", "u-emp-01 ", "u-emp-1", "u-emp-01\t"])
def test_bad_identity_401(svc, uid):
    check_err(svc.req("GET", "/expenses", uid), 401, "unauthenticated", None)
    check_err(svc.req("POST", "/expenses", uid, {"amount": "1.00", "currency": "USD", "category": "meals",
                                                 "description": "d"}), 401, "unauthenticated", None)


def test_identity_checked_before_validation(svc):
    check_err(svc.req("POST", "/expenses", "nobody", raw=b"garbage"), 401, "unauthenticated", None)
    assert svc.req("GET", "/expenses", "u-emp-01") == (200, {"items": []})


def test_every_seed_user_may_submit(svc):
    users = ["u-ceo", "u-vp-ops", "u-mgr-eng", "u-mgr-fin", "u-mgr-zero", "u-emp-01", "u-emp-02",
             "u-emp-03", "u-emp-04", "u-emp-05", "u-emp-06", "u-emp-07", "u-emp-08"]
    for n, u in enumerate(users, 1):
        b = svc.new(u)
        assert b["id"] == n and b["submitter_id"] == u


def test_amount_usd_over_nine_integer_digits(svc):
    # DEVIATION: contracts/api.md section 6.1 says money values returned by the service use the money
    # format (at most nine digits before the point), but amount_usd here has ten digits.
    b = svc.new(amount="999999999.99", currency="GBP")
    assert b["amount_usd"] == "1269999999.99"


def test_submit_event_recorded(svc):
    b = svc.new()
    st, a = svc.audit("u-emp-01", b["id"])
    assert st == 200 and len(a["items"]) == 1
    e = a["items"][0]
    assert set(e) == {"seq", "event", "actor_id", "from_status", "to_status", "at", "assigned_to", "reason"}
    assert e["seq"] == 1 and e["event"] == "submitted" and e["actor_id"] == "u-emp-01"
    assert e["from_status"] is None and e["to_status"] == "pending"
    assert e["assigned_to"] == "u-mgr-eng" and e["reason"] is None
    assert re.match(TS_RE, e["at"])
