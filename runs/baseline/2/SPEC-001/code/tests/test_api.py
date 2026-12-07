import json
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parent.parent
A, B = "u-emp-01", "u-emp-02"


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def start(db):
    port = free_port()
    proc = subprocess.Popen(
        [sys.executable, "-m", "app", "--port", str(port), "--db", str(db),
         "--seed", "seed/org.json"], cwd=ROOT)
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(url + "/health").status_code == 200:
                return proc, url
        except httpx.HTTPError:
            time.sleep(0.1)
    proc.kill()
    raise RuntimeError("service did not start")


@pytest.fixture(scope="module")
def svc(tmp_path_factory):
    proc, url = start(tmp_path_factory.mktemp("db") / "t.db")
    yield url
    proc.kill()
    proc.wait()


def body(**kw):
    d = {"amount": "10.00", "currency": "USD", "category": "meals", "description": "Lunch"}
    d.update(kw)
    return d


def post(url, user, payload, raw=False):
    h = {"X-User-Id": user} if user is not None else {}
    if raw:
        return httpx.post(url + "/expenses", headers=h, content=payload)
    return httpx.post(url + "/expenses", headers=h, json=payload)


def get(url, path, user):
    h = {"X-User-Id": user} if user is not None else {}
    return httpx.get(url + path, headers=h)


def test_health_no_auth(svc):
    r = httpx.get(svc + "/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}
    assert r.headers["content-type"].startswith("application/json")


@pytest.mark.parametrize("amount,cur,usd", [
    ("925.93", "EUR", "1000.00"), ("10.05", "INR", "0.12"), ("0.04", "INR", "0.00"),
    ("1.00", "GBP", "1.27"), ("0.01", "USD", "0.01"),
    ("999999999.99", "USD", "999999999.99"), ("0.50", "INR", "0.01")])
def test_submit_ok(svc, amount, cur, usd):
    r = post(svc, A, body(amount=amount, currency=cur, description="  x é "))
    assert r.status_code == 201
    j = r.json()
    assert j["amount_usd"] == usd and j["amount"] == amount and j["currency"] == cur
    assert j["submitter_id"] == A and j["status"] == "pending"
    assert j["description"] == "  x é " and isinstance(j["id"], int)
    assert j["created_at"].endswith("Z")
    assert get(svc, f"/expenses/{j['id']}", A).json() == j


@pytest.mark.parametrize("amount", [
    "0.00", "-1.00", "1", "1.5", "1.505", "01.00", " 1.00", "1e2", "1000000000.00",
    12.5, None, "12.50\n", "", "+1.00"])
def test_bad_amount(svc, amount):
    before = get(svc, "/expenses", A).json()
    r = post(svc, A, body(amount=amount))
    assert r.status_code == 422
    e = r.json()["error"]
    assert e["code"] == "validation_error" and e["field"] == "amount" and isinstance(e["message"], str)
    assert get(svc, "/expenses", A).json() == before


def test_missing_amount(svc):
    d = body()
    del d["amount"]
    assert post(svc, A, d).json()["error"]["field"] == "amount"


@pytest.mark.parametrize("k,v,f", [
    ("currency", "usd", "currency"), ("currency", "JPY", "currency"), ("currency", "", "currency"),
    ("currency", None, "currency"), ("category", "Travel", "category"),
    ("category", "food", "category"), ("category", 3, "category"),
    ("description", "", "description"), ("description", "   ", "description"),
    ("description", " \t\n", "description"), ("description", "a" * 501, "description"),
    ("description", 5, "description"), ("description", None, "description")])
def test_bad_fields(svc, k, v, f):
    r = post(svc, A, body(**{k: v}))
    assert r.status_code == 422 and r.json()["error"]["field"] == f


def test_missing_other_fields(svc):
    for k in ("currency", "category", "description"):
        d = body()
        del d[k]
        assert post(svc, A, d).json()["error"]["field"] == k


def test_description_limits(svc):
    assert post(svc, A, body(description="a" * 500)).status_code == 201
    assert post(svc, A, body(description="é" * 500)).status_code == 201
    assert post(svc, A, body(description="😀" * 500)).status_code == 201
    assert post(svc, A, body(description="😀" * 501)).status_code == 422


def test_first_invalid_reported(svc):
    r = post(svc, A, body(amount="x", currency="x", category="x", description=""))
    assert r.json()["error"]["field"] == "amount"
    r = post(svc, A, body(category="x", description=""))
    assert r.json()["error"]["field"] == "category"


def test_unknown_fields_ignored(svc):
    assert post(svc, A, body(extra=1, status="approved", id=99)).json()["status"] == "pending"


@pytest.mark.parametrize("raw", [b"[]", b'"text"', b"not json", b"", b"null", b"5", b"\xff\xfe"])
def test_non_object(svc, raw):
    r = post(svc, A, raw, raw=True)
    assert r.status_code == 422
    e = r.json()["error"]
    assert e["code"] == "validation_error" and e["field"] is None


@pytest.mark.parametrize("user", [None, "", "U-EMP-01", "nobody"])
def test_unauthenticated(svc, user):
    h = {"X-User-Id": user} if user is not None else {}
    for r in (httpx.post(svc + "/expenses", headers=h, content=b"garbage"),
              httpx.get(svc + "/expenses", headers=h),
              httpx.get(svc + "/expenses/1", headers=h),
              httpx.get(svc + "/expenses/abc/audit", headers=h),
              httpx.get(svc + "/expenses/99999", headers=h)):
        assert r.status_code == 401
        assert r.json()["error"] == {"code": "unauthenticated", "message": r.json()["error"]["message"], "field": None}


def test_list_isolation_and_order(svc):
    ids_a = [post(svc, A, body()).json()["id"] for _ in range(3)]
    other = post(svc, B, body()).json()["id"]
    la = [e["id"] for e in get(svc, "/expenses", A).json()["items"]]
    lb = [e["id"] for e in get(svc, "/expenses", B).json()["items"]]
    assert la == sorted(la) and set(ids_a) <= set(la) and other not in la
    assert other in lb and not set(ids_a) & set(lb)
    assert ids_a == sorted(ids_a) and other > ids_a[-1]
    assert get(svc, "/expenses", "u-emp-08").json() == {"items": []}


def test_get_and_404(svc):
    e = post(svc, A, body()).json()
    assert get(svc, f"/expenses/{e['id']}", B).status_code == 404
    for p in ("abc", "0", "07", "7.0", "-1", "999999999", f"{e['id']}x", "%31", "٣"):
        r = get(svc, f"/expenses/{p}", A)
        assert r.status_code == 404, p
        assert r.json()["error"] == {"code": "not_found", "message": r.json()["error"]["message"], "field": None}
    r = get(svc, f"/expenses/0{e['id']}", A)
    assert r.status_code == 404


def test_audit(svc):
    e = post(svc, A, body()).json()
    r = get(svc, f"/expenses/{e['id']}/audit", A)
    assert r.status_code == 200
    items = r.json()["items"]
    assert len(items) == 1
    ev = items[0]
    assert {k: ev[k] for k in ("seq", "event", "actor_id", "from_status", "to_status")} == {
        "seq": 1, "event": "submitted", "actor_id": A, "from_status": None, "to_status": "pending"}
    assert ev["at"].endswith("Z")
    assert get(svc, f"/expenses/{e['id']}/audit", B).status_code == 404
    assert get(svc, "/expenses/99999/audit", A).status_code == 404
    assert get(svc, "/expenses/07/audit", A).status_code == 404


def test_failed_submit_no_event_and_ids_unskipped(svc):
    a = post(svc, A, body()).json()["id"]
    post(svc, A, body(amount="bad"))
    b = post(svc, A, body()).json()["id"]
    assert b > a


def test_restart_keeps_data(tmp_path):
    db = tmp_path / "r.db"
    proc, url = start(db)
    try:
        e = post(url, A, body(description="persist")).json()
    finally:
        proc.kill()
        proc.wait()
    proc, url = start(db)
    try:
        assert get(url, "/expenses", A).json()["items"] == [e]
        assert len(get(url, f"/expenses/{e['id']}/audit", A).json()["items"]) == 1
        assert post(url, A, body()).json()["id"] > e["id"]
    finally:
        proc.kill()
        proc.wait()


@pytest.mark.parametrize("val", [" u-emp-01", "u-emp-01 "])
def test_unauthenticated_whitespace_raw(svc, val):
    port = int(svc.rsplit(":", 1)[1])
    req = "GET /expenses HTTP/1.1\r\nHost: x\r\nX-User-Id: " + val + "\r\nConnection: close\r\n\r\n"
    with socket.create_connection(("127.0.0.1", port)) as s:
        s.sendall(req.encode())
        data = b""
        while chunk := s.recv(4096):
            data += chunk
    assert data.startswith(b"HTTP/1.1 401")
