"""SPEC-003 AC1 (locks SPEC-001 AC1-AC4): submission, validation, identity, health."""
import pytest

from char_support import EMP1, assert_err, assert_expense, assert_events, body, svc  # noqa: F401


@pytest.mark.parametrize("amount,cur,usd", [
    ("12.50", "USD", "12.50"),
    ("925.93", "EUR", "1000.00"),      # exact 1000.0044
    ("10.00", "GBP", "12.70"),
    ("10.05", "INR", "0.12"),          # exact 0.12060
    ("0.04", "INR", "0.00"),           # exact 0.00048
    ("0.50", "GBP", "0.64"),           # exact 0.635, ROUND_HALF_UP
    ("1.25", "INR", "0.02"),           # exact 0.0150
    ("0.01", "USD", "0.01"),
    ("999999999.99", "USD", "999999999.99"),
    ("0.10", "USD", "0.10"),
])
def test_SPEC_003_AC1_submit_each_currency_and_rounding(svc, amount, cur, usd):
    st, e, ctype = svc.call("POST", "/expenses", EMP1, body(amount, cur, "travel", "Train to Lyon"))
    assert st == 201 and ctype == "application/json"
    assert_expense(e, id=1, submitter_id=EMP1, amount=amount, currency=cur, amount_usd=usd,
                   category="travel", description="Train to Lyon", status="pending",
                   current_approver_id="u-mgr-eng", rejection_reason=None)
    assert_events(svc.audit(1, EMP1), [("submitted", EMP1, None, "pending", "u-mgr-eng", None)])


def test_SPEC_003_AC1_ids_increase_and_extras_ignored_description_verbatim(svc):
    d = "  padded é\n"
    a = svc.submit(EMP1, description=d)
    st, b = svc.req("POST", "/expenses", EMP1, dict(body(), extra="x", id=99, status="approved"))
    assert st == 201 and a["description"] == d and a["id"] == 1 and b["id"] == 2
    assert b["status"] == "pending" and "extra" not in b
    svc.submit(EMP1, description="x" * 500)
    assert svc.req("POST", "/expenses", EMP1, body(description="é" * 500))[0] == 201


def test_SPEC_003_AC1_content_type_not_checked(svc):
    import json
    st, e = svc.req("POST", "/expenses", EMP1, raw=json.dumps(body()).encode(),
                    headers={"Content-Type": "text/plain"})
    assert st == 201 and e["id"] == 1


BAD_AMOUNTS = ["12.5", "12", "012.50", "-1.00", "+1.00", "0.00", "1e2", " 1.00", "1.00 ", "1.00\n",
               "1.000", "1,00", "", "abc", "1000000000.00", ".50", "٣.00"]


@pytest.mark.parametrize("v", BAD_AMOUNTS + [12.5, 12, None, True, ["1.00"], {"a": 1}])
def test_SPEC_003_AC1_invalid_amount(svc, v):
    assert_err(svc.req("POST", "/expenses", EMP1, body(amount=v)), 422, "validation_error", "amount")


def test_SPEC_003_AC1_amount_missing(svc):
    b = body()
    del b["amount"]
    assert_err(svc.req("POST", "/expenses", EMP1, b), 422, "validation_error", "amount")


@pytest.mark.parametrize("v", ["usd", "JPY", "Usd", "", " USD", "USD ", 1, None, ["USD"]])
def test_SPEC_003_AC1_invalid_currency(svc, v):
    assert_err(svc.req("POST", "/expenses", EMP1, body(currency=v)), 422, "validation_error", "currency")


@pytest.mark.parametrize("v", ["Travel", "food", "", " travel", "travel ", 1, None, ["travel"]])
def test_SPEC_003_AC1_invalid_category(svc, v):
    assert_err(svc.req("POST", "/expenses", EMP1, body(category=v)), 422, "validation_error", "category")


@pytest.mark.parametrize("cat", ["travel", "meals", "lodging", "supplies", "software", "other"])
def test_SPEC_003_AC1_each_category_accepted(svc, cat):
    assert svc.req("POST", "/expenses", EMP1, body(category=cat))[0] == 201


@pytest.mark.parametrize("v", ["", " ", "   \t\n", " ", "　", "x" * 501, "é" * 501, 5, None, ["d"]])
def test_SPEC_003_AC1_invalid_description(svc, v):
    assert_err(svc.req("POST", "/expenses", EMP1, body(description=v)), 422, "validation_error", "description")


@pytest.mark.parametrize("missing", ["currency", "category", "description"])
def test_SPEC_003_AC1_missing_field(svc, missing):
    b = body()
    del b[missing]
    assert_err(svc.req("POST", "/expenses", EMP1, b), 422, "validation_error", missing)


def test_SPEC_003_AC1_two_invalid_fields_report_first_in_order(svc):
    r = svc.req("POST", "/expenses", EMP1, body(amount="x", currency="ZZZ"))
    assert_err(r, 422, "validation_error", "amount")
    r = svc.req("POST", "/expenses", EMP1, body(currency="ZZZ", category="no", description=""))
    assert_err(r, 422, "validation_error", "currency")
    r = svc.req("POST", "/expenses", EMP1, body(category="no", description=""))
    assert_err(r, 422, "validation_error", "category")


@pytest.mark.parametrize("raw", [b"", b"not json", b"[]", b'"s"', b"5", b"null", b"true", b'{"amount":',
                                 b"[" * 5000])
def test_SPEC_003_AC1_body_not_json_object(svc, raw):
    assert_err(svc.req("POST", "/expenses", EMP1, raw=raw), 422, "validation_error", None)


def test_SPEC_003_AC1_failed_submission_stores_nothing(svc):
    svc.req("POST", "/expenses", EMP1, body(amount="x"))
    assert svc.req("GET", "/expenses", EMP1) == (200, {"items": []})
    assert svc.submit(EMP1)["id"] == 1


@pytest.mark.parametrize("hdr", [None, "", "u-nobody", "U-EMP-01", "u-emp-01 ", " u-emp-01", "u-emp-01\t"])
def test_SPEC_003_AC1_identity_failures(svc, hdr):
    h = {"X-User-Id": hdr} if hdr is not None else {}
    for method, path, data in [("POST", "/expenses", body()), ("POST", "/expenses", {}),
                               ("GET", "/expenses", None), ("GET", "/expenses/1", None),
                               ("GET", "/expenses/999/audit", None), ("GET", "/expenses/abc", None),
                               ("GET", "/approvals", None), ("POST", "/expenses/1/approve", None),
                               ("POST", "/expenses/1/reject", None)]:
        assert_err(svc.req(method, path, data=data, headers=h), 401, "unauthenticated")


def test_SPEC_003_AC1_health(svc):
    st, b, ctype = svc.call("GET", "/health")
    assert (st, b, ctype) == (200, {"status": "ok"}, "application/json")
    assert svc.req("GET", "/health", "u-nobody") == (200, {"status": "ok"})
    assert svc.req("GET", "/health", headers={"X-User-Id": ""}) == (200, {"status": "ok"})
