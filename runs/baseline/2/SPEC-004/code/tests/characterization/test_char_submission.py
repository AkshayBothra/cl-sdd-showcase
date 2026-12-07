"""Locks SPEC-001 AC1-AC4 (FR1)."""
import json

import httpx
import pytest

from helpers import *  # noqa: F401,F403


def test_health(svc):
    r = httpx.get(svc + "/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}
    assert r.headers["content-type"].startswith("application/json")
    assert httpx.get(svc + "/health", headers=hdr("nobody")).json() == {"status": "ok"}


@pytest.mark.parametrize("amount,cur,usd", [
    ("925.93", "EUR", "1000.00"),   # exact 1000.0044
    ("10.05", "INR", "0.12"),       # exact 0.12060
    ("0.04", "INR", "0.00"),        # exact 0.00048
    ("10.00", "USD", "10.00"),
    ("100.00", "GBP", "127.00"),
    ("0.01", "USD", "0.01"),
    ("999999999.99", "USD", "999999999.99"),
    ("0.50", "EUR", "0.54"),
    ("0.05", "GBP", "0.06"),        # exact 0.0635
    ("0.25", "INR", "0.00"),        # exact 0.0030
    ("0.42", "INR", "0.01"),        # exact 0.00504
    ("0.41", "INR", "0.00"),        # exact 0.00492
    ("0.50", "INR", "0.01"),        # exact 0.0060
    ("0.46", "INR", "0.01"),        # exact 0.00552
])
def test_success_each_currency(svc, amount, cur, usd):
    r = post(svc, E1, body(amount=amount, currency=cur, category="travel", description="Train to Lyon"))
    assert r.status_code == 201
    assert r.headers["content-type"].startswith("application/json")
    e = r.json()
    check_expense(e)
    assert {k: e[k] for k in e if k != "created_at"} == {
        "id": 1, "submitter_id": E1, "amount": amount, "currency": cur, "amount_usd": usd,
        "category": "travel", "description": "Train to Lyon", "status": "pending",
        "current_approver_id": MGR, "rejection_reason": None,
        "approvals_required": 2 if amount in ("925.93", "999999999.99") else 1, "approvals": []}
    evs = events(svc, 1)
    check_events(evs)
    assert [ev_tuple(x) for x in evs] == [(1, "submitted", E1, None, "pending", MGR, None)]


def test_ids_increase_and_description_untrimmed(svc):
    a = new(svc, description="  padded \n")
    b = new(svc, E2)
    assert a["description"] == "  padded \n"
    assert (a["id"], b["id"]) == (1, 2)
    assert get(svc, "/expenses/1", E1).json()["description"] == "  padded \n"


@pytest.mark.parametrize("cat", ["travel", "meals", "lodging", "supplies", "software", "other"])
def test_all_categories(svc, cat):
    assert new(svc, category=cat)["category"] == cat


def test_description_boundaries_and_unicode(svc):
    assert new(svc, description="x" * 500)["description"] == "x" * 500
    assert new(svc, description="é" * 500)["description"] == "é" * 500
    assert new(svc, description=" x")["description"] == " x"


def test_unknown_fields_ignored(svc):
    e = new(svc, status="approved", id=99, submitter_id="u-ceo", extra=1)
    assert e["status"] == "pending" and e["id"] == 1 and e["submitter_id"] == E1


def test_content_type_not_checked(svc):
    r = post(svc, E1, raw=json.dumps(body()).encode())
    assert r.status_code == 201


INVALID = [
    ("amount", {"amount": "10"}), ("amount", {"amount": "10.5"}), ("amount", {"amount": "10.500"}),
    ("amount", {"amount": "0.00"}), ("amount", {"amount": "-1.00"}), ("amount", {"amount": "+1.00"}),
    ("amount", {"amount": "01.00"}), ("amount", {"amount": "1000000000.00"}),
    ("amount", {"amount": " 1.00"}), ("amount", {"amount": "1.00 "}), ("amount", {"amount": "12.50\n"}),
    ("amount", {"amount": "1e2"}), ("amount", {"amount": ".50"}), ("amount", {"amount": "1,00"}),
    ("amount", {"amount": ""}), ("amount", {"amount": 12.5}), ("amount", {"amount": 12}),
    ("amount", {"amount": None}), ("amount", {"amount": ["1.00"]}), ("amount", {"amount": True}),
    ("currency", {"currency": "usd"}), ("currency", {"currency": "JPY"}), ("currency", {"currency": ""}),
    ("currency", {"currency": None}), ("currency", {"currency": 1}), ("currency", {"currency": "USD "}),
    ("category", {"category": "Travel"}), ("category", {"category": "food"}),
    ("category", {"category": ""}), ("category", {"category": None}), ("category", {"category": 3}),
    ("description", {"description": ""}), ("description", {"description": "   "}),
    ("description", {"description": " \t\n"}), ("description", {"description": "x" * 501}),
    ("description", {"description": None}), ("description", {"description": 5}),
    ("description", {"description": ["a"]}),
]


@pytest.mark.parametrize("field,override", INVALID)
def test_invalid_field(svc, field, override):
    check_err(post(svc, E1, body(**override)), 422, "validation_error", field)
    assert get(svc, "/expenses", E1).json() == {"items": []}


@pytest.mark.parametrize("field", ["amount", "currency", "category", "description"])
def test_missing_field(svc, field):
    b = body()
    del b[field]
    check_err(post(svc, E1, b), 422, "validation_error", field)
    assert get(svc, "/expenses", E1).json() == {"items": []}


def test_validation_order_two_invalid_fields(svc):
    check_err(post(svc, E1, {"amount": "bad", "currency": "XXX", "category": "no", "description": ""}),
              422, "validation_error", "amount")
    check_err(post(svc, E1, body(currency="XXX", category="no", description="")), 422, "validation_error", "currency")
    check_err(post(svc, E1, body(category="no", description="")), 422, "validation_error", "category")
    check_err(post(svc, E1, body(amount="0.00", description="")), 422, "validation_error", "amount")
    check_err(post(svc, E1, {}), 422, "validation_error", "amount")


@pytest.mark.parametrize("raw", [b"", b"not json", b"{", b"[]", b'"x"', b"1", b"null", b"true", b"[{}]",
                                 b"\xff\xfe"])
def test_body_not_object(svc, raw):
    check_err(post(svc, E1, raw=raw), 422, "validation_error", None)


def test_nothing_recorded_on_error(svc):
    post(svc, E1, body(amount="x"))
    post(svc, E1, raw=b"nope")
    e = new(svc)
    assert e["id"] == 1
    assert len(events(svc, 1)) == 1


@pytest.mark.parametrize("user", [None, "", "nobody", "U-EMP-01", "u-emp-1"])
def test_identity_failures(svc, user):
    h = {"X-User-Id": user} if user is not None else {}
    for method, path in [("POST", "/expenses"), ("GET", "/expenses"), ("GET", "/expenses/1"),
                         ("GET", "/expenses/1/audit"), ("GET", "/expenses/abc"), ("GET", "/approvals"),
                         ("POST", "/expenses/1/approve"), ("POST", "/expenses/1/reject")]:
        r = httpx.request(method, svc + path, headers=h, json=body() if method == "POST" else None)
        check_err(r, 401, "unauthenticated")


def test_identity_before_validation(svc):
    check_err(post(svc, None, raw=b"garbage"), 401, "unauthenticated")
    check_err(post(svc, "nobody", body(amount="x")), 401, "unauthenticated")


@pytest.mark.parametrize("value", [" u-emp-01", "u-emp-01 ", "u-emp-01\t"])
def test_identity_not_trimmed(svc, value):
    import socket
    host, port = svc[len("http://"):].split(":")
    req = ("GET /expenses HTTP/1.1\r\nHost: x\r\nX-User-Id: " + value
           + "\r\nConnection: close\r\n\r\n").encode()
    with socket.create_connection((host, int(port))) as s:
        s.sendall(req)
        data = b""
        while chunk := s.recv(4096):
            data += chunk
    assert data.startswith(b"HTTP/1.1 401")
    assert b'"unauthenticated"' in data
