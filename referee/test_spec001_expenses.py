"""SPEC-001 — Submit and list expenses (contracts/api.md).

Black-box HTTP tests. Every test creates the data it needs. Seed users are
referred to by their ids in seed/org.json.

Note: u-emp-08 is never used as a submitter in this file, so it is the
"user with no expenses" for AC5 (this file runs against its own fresh database).
"""

import json

import pytest


EMP1 = "u-emp-01"   # manager u-mgr-eng
EMP2 = "u-emp-02"   # peer of EMP1 (same manager, not in EMP1's chain)
EMP3 = "u-emp-03"
MGR_ENG = "u-mgr-eng"  # EMP1's manager
CEO = "u-ceo"
NO_EXPENSES_USER = "u-emp-08"  # never submits in this file

EVENT_KEYS = {"seq", "event", "actor_id", "from_status", "to_status", "at"}
EXPENSE_KEYS = {"id", "submitter_id", "amount", "currency", "amount_usd",
                "category", "description", "status", "created_at"}

spec = pytest.mark.spec("SPEC-001")


# ---------------------------------------------------------------------------
# AC1 — successful submission
# ---------------------------------------------------------------------------

@spec
@pytest.mark.ac("AC1")
def test_submit_valid_returns_201_with_expense_object(api):
    """AC1: "Given a running service and a seeded caller, When they `POST /expenses` with a valid
    body (§7), Then the response is `201` with an Expense object (§8) whose `amount`, `currency`,
    `category` and `description` equal the request values exactly, `submitter_id` is the caller,
    `status` is `"pending"` ..."""
    r = api.submit(EMP1, amount="925.93", currency="EUR", category="travel",
                   description="Train to Lyon")
    assert r.status_code == 201, r.text
    assert r.headers["content-type"].startswith("application/json")
    e = r.json()
    assert EXPENSE_KEYS <= set(e.keys())
    assert e["amount"] == "925.93"
    assert e["currency"] == "EUR"
    assert e["category"] == "travel"
    assert e["description"] == "Train to Lyon"
    assert e["submitter_id"] == EMP1
    assert e["status"] == "pending"
    assert isinstance(e["id"], int) and not isinstance(e["id"], bool) and e["id"] >= 1
    assert api.timestamp_re.match(e["created_at"]), e["created_at"]


@spec
@pytest.mark.ac("AC1")
def test_submit_ids_strictly_increase(api):
    """AC1: "... `id` is an integer greater than every earlier expense id ..." """
    first = api.submit_ok(EMP1)
    second = api.submit_ok(EMP2)
    third = api.submit_ok(EMP1)
    assert first["id"] < second["id"] < third["id"]


@spec
@pytest.mark.ac("AC1")
@pytest.mark.parametrize(
    "amount,currency,expected_usd",
    [
        ("925.93", "EUR", "1000.00"),     # exact 1000.0044
        ("10.05", "INR", "0.12"),         # exact 0.12060
        ("0.04", "INR", "0.00"),          # exact 0.00048
        ("12.50", "USD", "12.50"),
        ("1.50", "GBP", "1.91"),          # exact 1.905 -> ROUND_HALF_UP (half-even would give 1.90)
        ("0.50", "GBP", "0.64"),          # exact 0.635
        ("100.00", "GBP", "127.00"),
        ("4629.63", "EUR", "5000.00"),    # exact 5000.0004
        ("0.01", "USD", "0.01"),
        ("999999999.99", "USD", "999999999.99"),
        ("999999999.99", "INR", "12000000.00"),  # exact 11999999.99988
    ],
)
def test_submit_amount_usd_is_rounded_half_up(api, amount, currency, expected_usd):
    """AC1: "... and `amount_usd` is the amount times the seed `fx_to_usd` rate rounded
    ROUND_HALF_UP to two places (e.g. `"925.93"` EUR → `"1000.00"`, `"10.05"` INR → `"0.12"`)." """
    r = api.submit(EMP1, amount=amount, currency=currency)
    assert r.status_code == 201, r.text
    e = r.json()
    assert e["amount"] == amount
    assert e["currency"] == currency
    assert e["amount_usd"] == expected_usd


@spec
@pytest.mark.ac("AC1")
@pytest.mark.parametrize("amount", ["0.01", "999999999.99"])
def test_submit_amount_boundaries_are_valid(api, amount):
    """AC1: "... When they `POST /expenses` with a valid body (§7), Then the response is `201` ..."
    (boundary amounts `"0.01"` and `"999999999.99"` are valid, Appendix B §B.3)."""
    r = api.submit(EMP1, amount=amount)
    assert r.status_code == 201, r.text
    assert r.json()["amount"] == amount


@spec
@pytest.mark.ac("AC1")
@pytest.mark.parametrize("category", ["travel", "meals", "lodging", "supplies", "software", "other"])
def test_submit_each_category_is_valid(api, category):
    """AC1: "... When they `POST /expenses` with a valid body (§7), Then the response is `201` with
    an Expense object (§8) whose ... `category` ... equal[s] the request value exactly ..." """
    r = api.submit(EMP1, category=category)
    assert r.status_code == 201, r.text
    assert r.json()["category"] == category


@spec
@pytest.mark.ac("AC1")
def test_submit_description_of_500_non_ascii_code_points_is_valid(api):
    """AC1: "... with a valid body (§7), Then the response is `201` ... whose ... `description`
    equal[s] the request value exactly ..." (exactly 500 code points, non-ASCII, is valid)."""
    desc = "é€😀" * 166 + "ab"  # 500 code points
    assert len(desc) == 500
    r = api.submit(EMP1, description=desc)
    assert r.status_code == 201, r.text
    assert r.json()["description"] == desc


@spec
@pytest.mark.ac("AC1")
def test_submit_description_stored_without_trimming(api):
    """AC1: "... whose `amount`, `currency`, `category` and `description` equal the request values
    exactly ..." (description is not trimmed)."""
    desc = "  lunch with client \n\t"
    e = api.submit_ok(EMP1, description=desc)
    assert e["description"] == desc
    g = api.get(e["id"], EMP1)
    assert g.status_code == 200
    assert g.json()["description"] == desc


@spec
@pytest.mark.ac("AC1")
def test_submit_ignores_unknown_fields(api):
    """AC1: "... When they `POST /expenses` with a valid body (§7), Then the response is `201` ..."
    (fields not listed in §7 are ignored, including ones that look like server fields)."""
    r = api.submit(EMP1, amount="20.00", extra_field="x", status="approved",
                   submitter_id=EMP2, id=999999)
    assert r.status_code == 201, r.text
    e = r.json()
    assert e["submitter_id"] == EMP1
    assert e["status"] == "pending"
    assert "extra_field" not in e


@spec
@pytest.mark.ac("AC1")
def test_submit_content_type_not_checked(api):
    """AC1: "... When they `POST /expenses` with a valid body (§7), Then the response is `201` ..."
    (§7: `Content-Type` is not checked; the body is parsed as JSON)."""
    body = json.dumps({"amount": "5.00", "currency": "USD", "category": "meals",
                       "description": "coffee"})
    r = api.client.post("/expenses", content=body.encode(),
                        headers={"X-User-Id": EMP1, "Content-Type": "text/plain"})
    assert r.status_code == 201, r.text
    assert r.json()["amount"] == "5.00"


# ---------------------------------------------------------------------------
# AC2 — invalid amount
# ---------------------------------------------------------------------------

_MISSING = object()


@spec
@pytest.mark.ac("AC2")
@pytest.mark.parametrize(
    "amount",
    [
        "0.00", "-1.00", "1", "1.5", "1.505", "01.00", " 1.00", "1e2",
        "1000000000.00", 12.5, 12, None, _MISSING,
        "12.50\n", "+1.00", "1,000.00", "", "abc", "00.50", "1.00 ", True,
    ],
    ids=lambda v: "missing" if v is _MISSING else repr(v),
)
def test_submit_invalid_amount_is_422(api, amount):
    """AC2: "Given a seeded caller, When they `POST /expenses` with an `amount` that is not a money
    string greater than zero (any amount case in Appendix B §B.3), Then the response is `422` with
    body `{"error": {"code": "validation_error", "message": <string>, "field": "amount"}}`, and the
    caller's `GET /expenses` list is unchanged." """
    caller = EMP3
    api.submit_ok(caller)  # make sure the list is non-trivial
    before = api.list(caller).json()
    body = {"currency": "USD", "category": "other", "description": "x"}
    if amount is not _MISSING:
        body["amount"] = amount
    r = api.client.post("/expenses", json=body, headers={"X-User-Id": caller})
    api.err(r, 422, "validation_error", "amount")
    assert api.list(caller).json() == before


# ---------------------------------------------------------------------------
# AC3 — other invalid fields and non-object bodies
# ---------------------------------------------------------------------------

def _post_body_and_check_unchanged(api, caller, body_kwargs=None, raw=None):
    before = api.list(caller).json()
    if raw is not None:
        r = api.client.post("/expenses", content=raw, headers={"X-User-Id": caller})
    else:
        r = api.client.post("/expenses", json=body_kwargs, headers={"X-User-Id": caller})
    after = api.list(caller).json()
    return r, before, after


def _valid_body(**overrides):
    body = {"amount": "10.00", "currency": "USD", "category": "other", "description": "x"}
    for k, v in overrides.items():
        if v is _MISSING:
            body.pop(k, None)
        else:
            body[k] = v
    return body


@spec
@pytest.mark.ac("AC3")
@pytest.mark.parametrize("currency", ["usd", "JPY", "", None, 1, "Eur", " USD", _MISSING],
                         ids=lambda v: "missing" if v is _MISSING else repr(v))
def test_submit_invalid_currency_is_422(api, currency):
    """AC3: "Given a seeded caller and an otherwise valid body, When `currency` ... breaks its rule
    in §7 (cases in Appendix B §B.3) ..., Then the response is `422` `validation_error` with `field`
    naming that field ..., and nothing is stored." """
    api.submit_ok(EMP3)
    r, before, after = _post_body_and_check_unchanged(api, EMP3, _valid_body(currency=currency))
    api.err(r, 422, "validation_error", "currency")
    assert after == before


@spec
@pytest.mark.ac("AC3")
@pytest.mark.parametrize("category", ["Travel", "food", "", None, 3, "MEALS", _MISSING],
                         ids=lambda v: "missing" if v is _MISSING else repr(v))
def test_submit_invalid_category_is_422(api, category):
    """AC3: "Given a seeded caller and an otherwise valid body, When ... `category` ... breaks its
    rule in §7 (cases in Appendix B §B.3) ..., Then the response is `422` `validation_error` with
    `field` naming that field ..., and nothing is stored." """
    api.submit_ok(EMP3)
    r, before, after = _post_body_and_check_unchanged(api, EMP3, _valid_body(category=category))
    api.err(r, 422, "validation_error", "category")
    assert after == before


@spec
@pytest.mark.ac("AC3")
@pytest.mark.parametrize(
    "description",
    ["", "   ", "\t\n ", "x" * 501, "é" * 501, 42, None, ["a"], _MISSING],
    ids=lambda v: "missing" if v is _MISSING else (repr(v)[:20] + f"-len{len(v)}" if isinstance(v, str) else repr(v)),
)
def test_submit_invalid_description_is_422(api, description):
    """AC3: "Given a seeded caller and an otherwise valid body, When ... `description` breaks its
    rule in §7 (cases in Appendix B §B.3) ..., Then the response is `422` `validation_error` with
    `field` naming that field ..., and nothing is stored." """
    api.submit_ok(EMP3)
    r, before, after = _post_body_and_check_unchanged(api, EMP3, _valid_body(description=description))
    api.err(r, 422, "validation_error", "description")
    assert after == before


@spec
@pytest.mark.ac("AC3")
@pytest.mark.parametrize(
    "overrides,expected_field",
    [
        ({"amount": "0.00", "currency": "JPY"}, "amount"),
        ({"amount": 5, "description": ""}, "amount"),
        ({"currency": "usd", "category": "food"}, "currency"),
        ({"currency": _MISSING, "description": _MISSING}, "currency"),
        ({"category": "Travel", "description": "   "}, "category"),
        ({"amount": "1", "currency": "x", "category": "y", "description": ""}, "amount"),
    ],
)
def test_submit_several_invalid_fields_reports_first(api, overrides, expected_field):
    """AC3: "... Then the response is `422` `validation_error` with `field` naming that field (the
    first in the order `amount`, `currency`, `category`, `description` when several are invalid ...),
    and nothing is stored." """
    api.submit_ok(EMP3)
    r, before, after = _post_body_and_check_unchanged(api, EMP3, _valid_body(**overrides))
    api.err(r, 422, "validation_error", expected_field)
    assert after == before


@spec
@pytest.mark.ac("AC3")
@pytest.mark.parametrize(
    "raw",
    [b"[]", b'"text"', b"not json", b"", b"{", b"123", b"null",
     b'[{"amount": "10.00", "currency": "USD", "category": "other", "description": "x"}]'],
)
def test_submit_non_object_body_is_422_with_null_field(api, raw):
    """AC3: "... or the body is not a JSON object, Then the response is `422` `validation_error`
    with `field` ... `null` for a non-object body, and nothing is stored." """
    api.submit_ok(EMP3)
    r, before, after = _post_body_and_check_unchanged(api, EMP3, raw=raw)
    api.err(r, 422, "validation_error", None)
    assert after == before


# ---------------------------------------------------------------------------
# AC4 — identity
# ---------------------------------------------------------------------------

BAD_IDENTITIES = [
    pytest.param(None, id="missing"),
    pytest.param("", id="empty"),
    pytest.param("U-EMP-01", id="wrong-case"),
    pytest.param("u-nobody", id="unknown"),
    pytest.param("u-emp-1", id="near-miss"),
]


@spec
@pytest.mark.ac("AC4")
@pytest.mark.parametrize("user", BAD_IDENTITIES)
def test_post_expenses_bad_identity_is_401(api, user):
    """AC4: "Given a running service, When any of `POST /expenses`, ... is called with `X-User-Id`
    missing, empty, or not exactly a seeded user id, Then the response is `401` with `error.code`
    `"unauthenticated"` and `field` `null` ..." """
    r = api.submit(user)
    api.err(r, 401, "unauthenticated", None)


@spec
@pytest.mark.ac("AC4")
@pytest.mark.parametrize("user", BAD_IDENTITIES)
def test_post_expenses_bad_identity_and_bad_body_is_401(api, user):
    """AC4: "... Then the response is `401` with `error.code` `"unauthenticated"` and `field` `null`,
    even when the body is also invalid ..." """
    r = api.client.post("/expenses", content=b"not json", headers=api.h(user))
    api.err(r, 401, "unauthenticated", None)
    r = api.client.post("/expenses", json={"amount": "0.00"}, headers=api.h(user))
    api.err(r, 401, "unauthenticated", None)


@spec
@pytest.mark.ac("AC4")
def test_bad_identity_submission_stores_nothing(api):
    """AC4: "... When ... `POST /expenses` ... is called with `X-User-Id` ... not exactly a seeded
    user id, Then the response is `401` ..." (and no expense is created for the similarly named
    user)."""
    api.submit_ok(EMP1)
    before = api.list(EMP1).json()
    api.err(api.submit("U-EMP-01"), 401, "unauthenticated", None)
    assert api.list(EMP1).json() == before


@spec
@pytest.mark.ac("AC4")
@pytest.mark.parametrize("user", BAD_IDENTITIES)
def test_get_expenses_bad_identity_is_401(api, user):
    """AC4: "Given a running service, When any of ... `GET /expenses` ... is called with
    `X-User-Id` missing, empty, or not exactly a seeded user id, Then the response is `401` with
    `error.code` `"unauthenticated"` and `field` `null` ..." """
    api.err(api.list(user), 401, "unauthenticated", None)


@spec
@pytest.mark.ac("AC4")
@pytest.mark.parametrize("user", BAD_IDENTITIES)
def test_get_expense_bad_identity_is_401_for_existing_and_missing(api, user):
    """AC4: "... When any of ... `GET /expenses/{id}` ... is called with `X-User-Id` missing, empty,
    or not exactly a seeded user id, Then the response is `401` ... even when ... the expense does
    not exist ..." """
    e = api.submit_ok(EMP1)
    api.err(api.get(e["id"], user), 401, "unauthenticated", None)
    api.err(api.get(e["id"] + 1_000_000, user), 401, "unauthenticated", None)
    api.err(api.get("abc", user), 401, "unauthenticated", None)


@spec
@pytest.mark.ac("AC4")
@pytest.mark.parametrize("user", BAD_IDENTITIES)
def test_get_audit_bad_identity_is_401_for_existing_and_missing(api, user):
    """AC4: "... When any of ... `GET /expenses/{id}/audit` is called with `X-User-Id` missing,
    empty, or not exactly a seeded user id, Then the response is `401` ... even when ... the expense
    does not exist ..." """
    e = api.submit_ok(EMP1)
    api.err(api.audit(e["id"], user), 401, "unauthenticated", None)
    api.err(api.audit(e["id"] + 1_000_000, user), 401, "unauthenticated", None)


@spec
@pytest.mark.ac("AC4")
def test_health_without_header_is_200(api):
    """AC4: "... and `GET /health` without the header returns `200` `{"status": "ok"}`." """
    r = api.client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


@spec
@pytest.mark.ac("AC4")
@pytest.mark.parametrize("user", ["u-nobody", "", EMP1])
def test_health_ignores_header(api, user):
    """AC4: "... and `GET /health` without the header returns `200` `{"status": "ok"}`." (api §2: it
    ignores an `X-User-Id` header if sent)."""
    r = api.client.get("/health", headers={"X-User-Id": user})
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


# ---------------------------------------------------------------------------
# AC5 — list own expenses
# ---------------------------------------------------------------------------

@spec
@pytest.mark.ac("AC5")
def test_list_returns_only_callers_expenses_ascending(api):
    """AC5: "Given expenses submitted by two different users, When either calls `GET /expenses`,
    Then the response is `200` `{"items": [...]}` holding exactly that caller's expenses in ascending
    `id` order ..." """
    a1 = api.submit_ok(EMP1, amount="1.00")
    b1 = api.submit_ok(EMP2, amount="2.00")
    a2 = api.submit_ok(EMP1, amount="3.00")
    b2 = api.submit_ok(EMP2, amount="4.00")

    for caller, mine, theirs in ((EMP1, [a1, a2], [b1, b2]), (EMP2, [b1, b2], [a1, a2])):
        r = api.list(caller)
        assert r.status_code == 200
        body = r.json()
        assert set(body.keys()) >= {"items"}
        items = body["items"]
        ids = [e["id"] for e in items]
        assert ids == sorted(ids)
        assert len(ids) == len(set(ids))
        assert all(e["submitter_id"] == caller for e in items)
        for e in mine:
            assert e["id"] in ids
        for e in theirs:
            assert e["id"] not in ids


@spec
@pytest.mark.ac("AC5")
def test_list_items_equal_submitted_objects(api):
    """AC5: "... When either calls `GET /expenses`, Then the response is `200` `{"items": [...]}`
    holding exactly that caller's expenses ..." (each item is the stored Expense object)."""
    e = api.submit_ok(EMP1, amount="77.77", currency="GBP", category="supplies", description="pens")
    items = api.list(EMP1).json()["items"]
    match = [i for i in items if i["id"] == e["id"]]
    assert len(match) == 1
    for k in EXPENSE_KEYS:
        assert match[0][k] == e[k], k


@spec
@pytest.mark.ac("AC5")
def test_list_for_user_with_no_expenses_is_empty(api):
    """AC5: "... a user with none gets `{"items": []}`." (u-emp-08 never submits in this file, while
    other users do.)"""
    api.submit_ok(EMP1)
    r = api.list(NO_EXPENSES_USER)
    assert r.status_code == 200
    assert r.json() == {"items": []}


# ---------------------------------------------------------------------------
# AC6 — read one expense
# ---------------------------------------------------------------------------

@spec
@pytest.mark.ac("AC6")
def test_get_own_expense_returns_same_object(api):
    """AC6: "Given an expense submitted by user A, When A calls `GET /expenses/{id}`, Then the
    response is `200` with the same Expense object returned at submission ..." """
    e = api.submit_ok(EMP1, amount="10.05", currency="INR", category="meals", description="chai")
    r = api.get(e["id"], EMP1)
    assert r.status_code == 200
    assert r.json() == e


@spec
@pytest.mark.ac("AC6")
@pytest.mark.parametrize("other", [EMP2, "u-mgr-fin", "u-emp-05"])
def test_get_expense_by_unrelated_user_is_404(api, other):
    """AC6: "... When any other seeded user calls it ..., Then the response is `404` with
    `error.code` `"not_found"`." (users outside the submitter's management chain)"""
    e = api.submit_ok(EMP1)
    api.err(api.get(e["id"], other), 404, "not_found", None)


@spec
@pytest.mark.ac("AC6")
@pytest.mark.superseded_by("SPEC-002")
@pytest.mark.parametrize("other", [MGR_ENG, "u-vp-ops", CEO])
def test_get_expense_by_submitters_manager_is_404(api, other):
    """AC6: "... When any other seeded user calls it ..., Then the response is `404` with
    `error.code` `"not_found"`." (users in the submitter's management chain; SPEC-002 lets them
    see it)"""
    e = api.submit_ok(EMP1)
    api.err(api.get(e["id"], other), 404, "not_found", None)


@spec
@pytest.mark.ac("AC6")
@pytest.mark.parametrize("path_id", ["abc", "0", "-1", "99999999999", "1.0", "%20"])
def test_get_expense_with_malformed_or_unknown_id_is_404(api, path_id):
    """AC6: "... When ... anyone calls it with an id that does not exist or is not in exact decimal
    form (`abc`, `0`, `07`), Then the response is `404` with `error.code` `"not_found"`." """
    api.submit_ok(EMP1)
    api.err(api.get(path_id, EMP1), 404, "not_found", None)


@spec
@pytest.mark.ac("AC6")
def test_get_expense_with_leading_zero_or_decimal_id_is_404(api):
    """AC6: "... When ... anyone calls it with an id that ... is not in exact decimal form (`abc`,
    `0`, `07`), Then the response is `404` with `error.code` `"not_found"`." (the submitter, for
    their own expense's id written as `0<id>`, `<id>.0` or `+<id>`)"""
    e = api.submit_ok(EMP1)
    assert api.get(e["id"], EMP1).status_code == 200
    for form in (f"0{e['id']}", f"00{e['id']}", f"{e['id']}.0", f"+{e['id']}"):
        api.err(api.get(form, EMP1), 404, "not_found", None)


@spec
@pytest.mark.ac("AC6")
def test_get_nonexistent_id_is_404(api):
    """AC6: "... When ... anyone calls it with an id that does not exist ..., Then the response is
    `404` with `error.code` `"not_found"`." """
    e = api.submit_ok(EMP1)
    api.err(api.get(e["id"] + 1_000_000, EMP1), 404, "not_found", None)


# ---------------------------------------------------------------------------
# AC7 — history
# ---------------------------------------------------------------------------

@spec
@pytest.mark.ac("AC7")
def test_audit_of_new_expense_has_one_submitted_event(api):
    """AC7: "Given a newly submitted expense, When its submitter calls `GET /expenses/{id}/audit`,
    Then the response is `200` with exactly one event `{"seq": 1, "event": "submitted", "actor_id":
    <submitter>, "from_status": null, "to_status": "pending", "at": <timestamp §6.4>}` ..." """
    e = api.submit_ok(EMP1)
    r = api.audit(e["id"], EMP1)
    assert r.status_code == 200
    items = r.json()["items"]
    assert len(items) == 1
    ev = items[0]
    assert EVENT_KEYS <= set(ev.keys())
    assert ev["seq"] == 1
    assert ev["event"] == "submitted"
    assert ev["actor_id"] == EMP1
    assert ev["from_status"] is None
    assert ev["to_status"] == "pending"
    assert api.timestamp_re.match(ev["at"]), ev["at"]


@spec
@pytest.mark.ac("AC7")
def test_reading_records_no_event(api):
    """AC7: "... When its submitter calls `GET /expenses/{id}/audit`, Then the response is `200`
    with exactly one event ..." (repeated reads record nothing)."""
    e = api.submit_ok(EMP1)
    api.get(e["id"], EMP1)
    api.list(EMP1)
    api.audit(e["id"], EMP1)
    items = api.events(e["id"], EMP1)
    assert len(items) == 1
    assert items[0]["seq"] == 1


@spec
@pytest.mark.ac("AC7")
def test_failed_submission_records_no_event(api):
    """AC7: "... a failed submission records no event ..." (no expense appears, and existing
    histories are unchanged)."""
    e = api.submit_ok(EMP1)
    before_list = api.list(EMP1).json()
    before_events = api.events(e["id"], EMP1)
    api.err(api.submit(EMP1, amount="0.00"), 422, "validation_error", "amount")
    api.err(api.submit(EMP1, description=""), 422, "validation_error", "description")
    assert api.list(EMP1).json() == before_list
    assert api.events(e["id"], EMP1) == before_events
    nxt = api.submit_ok(EMP1)
    assert len(api.events(nxt["id"], EMP1)) == 1


@spec
@pytest.mark.ac("AC7")
@pytest.mark.parametrize("other", [EMP2, "u-mgr-fin"])
def test_audit_by_unrelated_user_is_404(api, other):
    """AC7: "... and any other user, or a non-existent id, gets `404 not_found`." (users outside the
    submitter's management chain)"""
    e = api.submit_ok(EMP1)
    api.err(api.audit(e["id"], other), 404, "not_found", None)


@spec
@pytest.mark.ac("AC7")
@pytest.mark.superseded_by("SPEC-002")
@pytest.mark.parametrize("other", [MGR_ENG, CEO])
def test_audit_by_submitters_manager_is_404(api, other):
    """AC7: "... and any other user, or a non-existent id, gets `404 not_found`." (users in the
    submitter's management chain; SPEC-002 lets them see it)"""
    e = api.submit_ok(EMP1)
    api.err(api.audit(e["id"], other), 404, "not_found", None)


@spec
@pytest.mark.ac("AC7")
@pytest.mark.parametrize("suffix", ["+1000000", "abc", "0", "0-prefixed"])
def test_audit_nonexistent_id_is_404(api, suffix):
    """AC7: "... and any other user, or a non-existent id, gets `404 not_found`." """
    e = api.submit_ok(EMP1)
    path_id = {"+1000000": e["id"] + 1_000_000, "abc": "abc", "0": "0",
               "0-prefixed": f"0{e['id']}"}[suffix]
    api.err(api.audit(path_id, EMP1), 404, "not_found", None)
