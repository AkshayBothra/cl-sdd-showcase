"""Integration tests over HTTP. IDs: SPEC-001-AC#."""
import re

import pytest

from conftest import VALID

TS = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{1,6})?Z$")
ERR_KEYS = {"code", "message", "field"}


def test_SPEC_001_AC1_create_returns_expense(svc):
    r = svc.post(VALID)
    assert r.status_code == 201
    assert r.headers["content-type"].startswith("application/json")
    e = r.json()
    assert e["amount"] == "925.93" and e["currency"] == "EUR"
    assert e["amount_usd"] == "1000.00"
    assert e["category"] == "travel" and e["description"] == "Train to Lyon"
    assert e["submitter_id"] == "u-emp-01" and e["status"] == "pending"
    assert isinstance(e["id"], int) and TS.match(e["created_at"])


def test_SPEC_001_AC1_ids_increase_and_inr_rounding(svc):
    a = svc.post(VALID).json()
    b = svc.post({**VALID, "amount": "10.05", "currency": "INR"}, user="u-emp-02").json()
    assert b["id"] > a["id"]
    assert b["amount_usd"] == "0.12"


def test_SPEC_001_AC1_description_exact_and_unicode_500(svc):
    d = "  é😀 " + "x" * 495
    assert len(d) == 500
    e = svc.post({**VALID, "description": d}).json()
    assert e["description"] == d
    assert svc.req("GET", f"/expenses/{e['id']}", "u-emp-01").json()["description"] == d


def test_SPEC_001_AC1_unknown_fields_ignored_and_non_json_content_type(svc):
    r = svc.req("POST", "/expenses", "u-emp-01",
                content=b'{"amount":"1.00","currency":"USD","category":"other",'
                        b'"description":"d","zzz":1}',
                headers={"Content-Type": "text/plain"})
    assert r.status_code == 201


@pytest.mark.parametrize("amount", [
    "0.00", "-1.00", "1", "1.5", "1.505", "01.00", " 1.00", "1e2", "1000000000.00",
    12.5, None, "missing"])
def test_SPEC_001_AC2_bad_amount(fresh, amount):
    body = dict(VALID)
    if amount == "missing":
        del body["amount"]
    else:
        body["amount"] = amount
    r = fresh.post(body)
    assert r.status_code == 422
    err = r.json()["error"]
    assert set(err) == ERR_KEYS
    assert err["code"] == "validation_error" and err["field"] == "amount"
    assert isinstance(err["message"], str)
    assert fresh.req("GET", "/expenses", "u-emp-01").json() == {"items": []}


def test_SPEC_001_AC2_boundary_amounts_valid(fresh):
    assert fresh.post({**VALID, "amount": "0.01"}).status_code == 201
    assert fresh.post({**VALID, "amount": "999999999.99"}).status_code == 201


@pytest.mark.parametrize("field,value", [
    ("currency", "usd"), ("currency", "JPY"), ("currency", ""), ("currency", None),
    ("category", "Travel"), ("category", "food"), ("category", None),
    ("description", ""), ("description", "   "), ("description", "a" * 501),
    ("description", 5), ("description", None),
])
def test_SPEC_001_AC3_bad_field(fresh, field, value):
    r = fresh.post({**VALID, field: value})
    assert r.status_code == 422
    assert r.json()["error"]["field"] == field
    assert r.json()["error"]["code"] == "validation_error"
    assert fresh.req("GET", "/expenses", "u-emp-01").json() == {"items": []}


def test_SPEC_001_AC3_missing_fields_and_order(fresh):
    for f in ("currency", "category", "description"):
        b = dict(VALID)
        del b[f]
        assert fresh.post(b).json()["error"]["field"] == f
    r = fresh.post({"amount": "x", "currency": "x", "category": "x", "description": ""})
    assert r.json()["error"]["field"] == "amount"
    r = fresh.post({**VALID, "category": "x", "description": ""})
    assert r.json()["error"]["field"] == "category"


@pytest.mark.parametrize("raw", [b"[]", b'"text"', b"not json", b"", b"5", b"null"])
def test_SPEC_001_AC3_non_object_body(fresh, raw):
    r = fresh.req("POST", "/expenses", "u-emp-01", content=raw)
    assert r.status_code == 422
    assert r.json()["error"] == {
        "code": "validation_error", "message": r.json()["error"]["message"], "field": None}
    assert fresh.req("GET", "/expenses", "u-emp-01").json() == {"items": []}


def test_SPEC_001_AC3_description_500_ok_501_rejected(fresh):
    assert fresh.post({**VALID, "description": "é" * 500}).status_code == 201
    assert fresh.post({**VALID, "description": "é" * 501}).status_code == 422


def _raw(svc, method, path, user, body):
    """Send a request whose header value has padding (httpx refuses to)."""
    import json
    import socket
    data = json.dumps(body).encode() if body is not None else b""
    head = (f"{method} {path} HTTP/1.1\r\nHost: x\r\nX-User-Id: {user}\r\n"
            f"Content-Length: {len(data)}\r\nConnection: close\r\n\r\n").encode()
    with socket.create_connection(("127.0.0.1", svc.port), timeout=5) as s:
        s.sendall(head + data)
        buf = b""
        while chunk := s.recv(65536):
            buf += chunk
    status = int(buf.split(b" ", 2)[1])
    payload = json.loads(buf.split(b"\r\n\r\n", 1)[1])

    class R:
        status_code = status

        @staticmethod
        def json():
            return payload
    return R


BAD_USERS = [None, "", "U-EMP-01", " u-emp-01", "u-emp-01 ", "nobody"]


@pytest.mark.parametrize("user", BAD_USERS)
def test_SPEC_001_AC4_unauthenticated(svc, user):
    for method, path, kw in [
        ("POST", "/expenses", {"json": {"bad": 1}}),
        ("POST", "/expenses", {"json": VALID}),
        ("GET", "/expenses", {}),
        ("GET", "/expenses/1", {}),
        ("GET", "/expenses/999999", {}),
        ("GET", "/expenses/abc", {}),
        ("GET", "/expenses/1/audit", {}),
    ]:
        if user is not None and user != user.strip():
            r = _raw(svc, method, path, user, kw.get("json"))
        else:
            h = {} if user is None else {"X-User-Id": user}
            r = svc.req(method, path, headers=h, **kw)
        assert r.status_code == 401, (method, path, user)
        assert r.json()["error"] == {
            "code": "unauthenticated", "message": r.json()["error"]["message"], "field": None}


def test_SPEC_001_AC4_health_needs_no_identity(svc):
    r = svc.req("GET", "/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}
    assert svc.req("GET", "/health", "bogus").json() == {"status": "ok"}


def test_SPEC_001_AC5_list_scoped_and_ordered(fresh):
    ids = {"u-emp-01": [], "u-emp-02": []}
    for u in ["u-emp-01", "u-emp-02", "u-emp-01", "u-emp-01", "u-emp-02"]:
        ids[u].append(fresh.post(VALID, user=u).json()["id"])
    for u, expected in ids.items():
        r = fresh.req("GET", "/expenses", u)
        assert r.status_code == 200
        items = r.json()["items"]
        assert [i["id"] for i in items] == expected == sorted(expected)
        assert all(i["submitter_id"] == u for i in items)
    assert fresh.req("GET", "/expenses", "u-emp-03").json() == {"items": []}


def test_SPEC_001_AC5_data_survives_restart(fresh):
    e = fresh.post(VALID).json()
    fresh.stop()
    fresh.start()
    assert fresh.req("GET", "/expenses", "u-emp-01").json() == {"items": [e]}
    assert fresh.post(VALID).json()["id"] > e["id"]
    assert len(fresh.req("GET", f"/expenses/{e['id']}/audit", "u-emp-01").json()["items"]) == 1


def test_SPEC_001_AC6_get_own_matches_submission(svc):
    e = svc.post(VALID).json()
    r = svc.req("GET", f"/expenses/{e['id']}", "u-emp-01")
    assert r.status_code == 200 and r.json() == e


def test_SPEC_001_AC6_other_user_and_missing_are_404(svc):
    e = svc.post(VALID).json()
    for path, user in [(f"/expenses/{e['id']}", "u-emp-02"), ("/expenses/99999999", "u-emp-01"),
                       ("/expenses/abc", "u-emp-01"), ("/expenses/0", "u-emp-01"),
                       (f"/expenses/0{e['id']}", "u-emp-01"), (f"/expenses/{e['id']}.0", "u-emp-01"),
                       ("/expenses/%D9%A1", "u-emp-01")]:
        r = svc.req("GET", path, user)
        assert r.status_code == 404, path
        assert r.json()["error"]["code"] == "not_found"
        assert r.json()["error"]["field"] is None


def test_SPEC_001_AC6_AC7_huge_ids_are_404(svc):
    for path in ["/expenses/99999999999999999999", "/expenses/9223372036854775808",
                 "/expenses/9223372036854775808/audit", "/expenses/" + "9" * 5000]:
        r = svc.req("GET", path, "u-emp-01")
        assert r.status_code == 404, path
        assert r.json()["error"]["code"] == "not_found"


def test_SPEC_001_AC7_audit_single_submitted_event(svc):
    e = svc.post(VALID, user="u-emp-03").json()
    r = svc.req("GET", f"/expenses/{e['id']}/audit", "u-emp-03")
    assert r.status_code == 200
    items = r.json()["items"]
    assert len(items) == 1
    ev = items[0]
    at = ev.pop("at")
    assert TS.match(at)
    assert ev == {"seq": 1, "event": "submitted", "actor_id": "u-emp-03",
                  "from_status": None, "to_status": "pending",
                  # SPEC-002 delta D7 adds these two event fields (u-emp-03 -> u-mgr-eng)
                  "assigned_to": "u-mgr-eng", "reason": None}


def test_SPEC_001_AC7_failed_submit_records_no_event_and_hidden_from_others(fresh):
    assert fresh.post({**VALID, "amount": "0.00"}).status_code == 422
    e = fresh.post(VALID).json()
    assert e["id"] == 1
    assert fresh.req("GET", "/expenses/2/audit", "u-emp-01").status_code == 404
    for path, user in [(f"/expenses/{e['id']}/audit", "u-emp-02"),
                       ("/expenses/777/audit", "u-emp-01"),
                       ("/expenses/x/audit", "u-emp-01")]:
        r = fresh.req("GET", path, user)
        assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    # reading records nothing
    fresh.req("GET", f"/expenses/{e['id']}", "u-emp-01")
    assert len(fresh.req("GET", f"/expenses/{e['id']}/audit", "u-emp-01").json()["items"]) == 1
