"""Locks SPEC-001 AC1-AC4 (api.md sections 2, 4, 5, 6, 7)."""
import json
import urllib.request

import pytest

from charlib import GOOD, assert_error, assert_events, assert_expense


def test_health(c):
    assert c.call("GET", "/health", user=None) == (200, {"status": "ok"})


def test_health_ignores_bad_identity(c):
    assert c.call("GET", "/health", user="nobody") == (200, {"status": "ok"})


@pytest.mark.parametrize("amount,cur,usd", [
    ("925.93", "EUR", "1000.00"),   # exact 1000.0044
    ("10.05", "INR", "0.12"),       # exact 0.12060
    ("0.04", "INR", "0.00"),        # exact 0.00048
    ("12.50", "USD", "12.50"),
    ("100.00", "GBP", "127.00"),
    ("0.01", "USD", "0.01"),
    ("0.50", "EUR", "0.54"),
    ("0.05", "INR", "0.00"),        # exact 0.0006
    ("0.42", "INR", "0.01"),        # exact 0.00504
    ("0.50", "INR", "0.01"),        # exact 0.00600
    ("41.67", "INR", "0.50"),       # exact 0.50004
    ("4.25", "INR", "0.05"),        # exact 0.0510
    ("0.04", "EUR", "0.04"),        # exact 0.0432
    ("0.01", "GBP", "0.01"),        # exact 0.0127
    ("5.25", "GBP", "6.67"),        # exact 6.6675 -> half-up
    ("31.25", "INR", "0.38"),       # exact 0.37500 -> half-up tie
    ("999999999.99", "GBP", "1269999999.99"),  # exact 1269999999.9873
])
def test_submit_success_each_currency_and_rounding(c, amount, cur, usd):
    st, b = c.call("POST", "/expenses", "u-emp-01",
                   {"amount": amount, "currency": cur, "category": "meals", "description": "d"})
    assert st == 201
    assert_expense(b, id=1, submitter_id="u-emp-01", amount=amount, currency=cur, amount_usd=usd,
                   category="meals", description="d", status="pending",
                   current_approver_id="u-mgr-eng", rejection_reason=None)


def test_submit_full_example_and_ids_increase(c):
    st, b = c.call("POST", "/expenses", "u-emp-01", GOOD)
    assert st == 201
    assert_expense(b, id=1, amount_usd="1000.00", description="Train to Lyon")
    assert_expense(c.submit("u-emp-02"), id=2, submitter_id="u-emp-02")


def test_submit_records_one_submitted_event(c):
    e = c.submit()
    assert_events(c.history(e["id"], "u-emp-01"),
                  [("submitted", "u-emp-01", None, "pending", "u-mgr-eng", None)])


def test_submit_no_manager_is_pending_without_approver(c):
    e = c.submit("u-ceo")
    assert_expense(e, status="pending", current_approver_id=None, submitter_id="u-ceo")
    assert_events(c.history(e["id"], "u-ceo"),
                  [("submitted", "u-ceo", None, "pending", None, None)])


def test_description_stored_exactly_and_length_bounds(c):
    d = "  padded é\U0001F600 \n"
    assert c.submit(description=d)["description"] == d
    assert c.submit(description="x" * 500)["description"] == "x" * 500
    assert c.submit(description="\U0001F600" * 500)["description"] == "\U0001F600" * 500
    assert c.submit(description="a")["description"] == "a"


def test_unknown_fields_ignored(c):
    st, b = c.call("POST", "/expenses", "u-emp-01", dict(GOOD, status="approved", id=99, junk=1))
    assert st == 201
    assert_expense(b, id=1, status="pending")
    assert "junk" not in b


def test_content_type_not_checked(c):
    req = urllib.request.Request(c.base + "/expenses", data=json.dumps(GOOD).encode(), method="POST")
    req.add_header("X-User-Id", "u-emp-01")
    req.add_header("Content-Type", "text/plain")
    assert urllib.request.urlopen(req).status == 201


@pytest.mark.parametrize("amount", [
    "12.5", "12", "12.500", ".50", "1,000.00", "-1.00", "+1.00", "01.00", "1e2", " 1.00",
    "1.00 ", "1.00\n", "1000000000.00", "abc", "", "0.00", "٣.٠٠",
])
def test_invalid_amount_strings(c, amount):
    assert_error(c.call("POST", "/expenses", "u-emp-01", dict(GOOD, amount=amount)),
                 422, "validation_error", "amount")


@pytest.mark.parametrize("amount", [12.5, 12, 0, None, True, ["1.00"], {"a": 1}])
def test_invalid_amount_types(c, amount):
    assert_error(c.call("POST", "/expenses", "u-emp-01", dict(GOOD, amount=amount)),
                 422, "validation_error", "amount")


def test_missing_amount(c):
    b = {k: v for k, v in GOOD.items() if k != "amount"}
    assert_error(c.call("POST", "/expenses", "u-emp-01", b), 422, "validation_error", "amount")


def test_amount_bounds(c):
    assert c.submit(amount="999999999.99")["amount"] == "999999999.99"
    assert c.submit(amount="0.01")["amount"] == "0.01"
    assert c.submit(amount="0.10")["amount"] == "0.10"


@pytest.mark.parametrize("cur", ["usd", "Eur", "JPY", "", " USD", "USD ", "EURO"])
def test_invalid_currency_values(c, cur):
    assert_error(c.call("POST", "/expenses", "u-emp-01", dict(GOOD, currency=cur)),
                 422, "validation_error", "currency")


@pytest.mark.parametrize("cur", [None, 1, True, ["USD"]])
def test_invalid_currency_types(c, cur):
    assert_error(c.call("POST", "/expenses", "u-emp-01", dict(GOOD, currency=cur)),
                 422, "validation_error", "currency")


def test_missing_currency(c):
    b = {k: v for k, v in GOOD.items() if k != "currency"}
    assert_error(c.call("POST", "/expenses", "u-emp-01", b), 422, "validation_error", "currency")


def test_every_category_accepted(c):
    for cat in ["travel", "meals", "lodging", "supplies", "software", "other"]:
        assert c.submit(category=cat)["category"] == cat


@pytest.mark.parametrize("cat", ["Travel", "MEALS", "food", "", " travel", "other "])
def test_invalid_category_values(c, cat):
    assert_error(c.call("POST", "/expenses", "u-emp-01", dict(GOOD, category=cat)),
                 422, "validation_error", "category")


@pytest.mark.parametrize("cat", [None, 3, False, ["travel"]])
def test_invalid_category_types(c, cat):
    assert_error(c.call("POST", "/expenses", "u-emp-01", dict(GOOD, category=cat)),
                 422, "validation_error", "category")


def test_missing_category(c):
    b = {k: v for k, v in GOOD.items() if k != "category"}
    assert_error(c.call("POST", "/expenses", "u-emp-01", b), 422, "validation_error", "category")


@pytest.mark.parametrize("d", ["", " ", "   ", "\t\n", " ", "  　", "x" * 501,
                               "\U0001F600" * 501])
def test_invalid_description_values(c, d):
    assert_error(c.call("POST", "/expenses", "u-emp-01", dict(GOOD, description=d)),
                 422, "validation_error", "description")


@pytest.mark.parametrize("d", [None, 5, True, ["a"], {"a": "b"}])
def test_invalid_description_types(c, d):
    assert_error(c.call("POST", "/expenses", "u-emp-01", dict(GOOD, description=d)),
                 422, "validation_error", "description")


def test_missing_description(c):
    b = {k: v for k, v in GOOD.items() if k != "description"}
    assert_error(c.call("POST", "/expenses", "u-emp-01", b), 422, "validation_error", "description")


def test_two_invalid_fields_reports_first_in_order(c):
    bad = {"amount": "x", "currency": "XXX", "category": "zzz", "description": ""}
    assert_error(c.call("POST", "/expenses", "u-emp-01", bad), 422, "validation_error", "amount")
    bad["amount"] = "1.00"
    assert_error(c.call("POST", "/expenses", "u-emp-01", bad), 422, "validation_error", "currency")
    bad["currency"] = "USD"
    assert_error(c.call("POST", "/expenses", "u-emp-01", bad), 422, "validation_error", "category")
    bad["category"] = "meals"
    assert_error(c.call("POST", "/expenses", "u-emp-01", bad), 422, "validation_error", "description")


def test_empty_object_reports_amount(c):
    assert_error(c.call("POST", "/expenses", "u-emp-01", {}), 422, "validation_error", "amount")


@pytest.mark.parametrize("raw", [b"", b"not json", b"[]", b'["a"]', b"null", b'"str"', b"12",
                                 b"true", b'{"amount": ', b"\xff\xfe"])
def test_body_not_a_json_object(c, raw):
    assert_error(c.call("POST", "/expenses", "u-emp-01", raw=raw), 422, "validation_error", None)


def test_failed_submission_stores_nothing(c):
    c.call("POST", "/expenses", "u-emp-01", dict(GOOD, amount="0.00"))
    c.call("POST", "/expenses", "u-emp-01", raw=b"junk")
    assert c.call("GET", "/expenses", "u-emp-01") == (200, {"items": []})
    assert c.call("GET", "/expenses/1", "u-emp-01")[0] == 404
    assert c.submit()["id"] == 1


@pytest.mark.parametrize("method,path", [
    ("GET", "/expenses"), ("POST", "/expenses"), ("GET", "/expenses/1"),
    ("GET", "/expenses/1/audit"), ("POST", "/expenses/1/approve"),
    ("POST", "/expenses/1/reject"), ("GET", "/approvals"), ("GET", "/expenses/abc"),
])
@pytest.mark.parametrize("user", [None, "", "nobody", "U-EMP-01", "u-emp-01 "])
def test_identity_failures_401(c, method, path, user):
    body = GOOD if method == "POST" else None
    assert_error(c.call(method, path, user, body), 401, "unauthenticated")


def test_identity_checked_before_validation(c):
    assert_error(c.call("POST", "/expenses", None, raw=b"junk"), 401, "unauthenticated")
    assert_error(c.call("POST", "/expenses", "ghost", dict(GOOD, amount="bad")), 401, "unauthenticated")


def test_unauthenticated_submit_stores_nothing(c):
    c.call("POST", "/expenses", "ghost", GOOD)
    assert c.call("GET", "/expenses", "u-emp-01") == (200, {"items": []})
