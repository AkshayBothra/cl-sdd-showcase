"""SPEC-002 integration tests over HTTP."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_http import Server, VALID, err_of  # noqa: E402


@pytest.fixture(scope="module")
def srv(tmp_path_factory):
    s = Server(tmp_path_factory.mktemp("db2") / "t.db").start()
    yield s
    s.stop()


def sub(srv, user, amount="100.00", cur="USD"):
    r = srv.req("POST", "/expenses", user, json=dict(VALID, amount=amount, currency=cur))
    assert r.status_code == 201
    return r.json()


def events(srv, user, eid):
    return srv.req("GET", f"/expenses/{eid}/audit", user).json()["items"]


def test_SPEC_002_AC1_routing_and_approvals_list(srv):
    a = sub(srv, "u-emp-03")
    assert a["current_approver_id"] == "u-mgr-eng" and a["rejection_reason"] is None
    ev = events(srv, "u-emp-03", a["id"])[0]
    assert ev["assigned_to"] == "u-mgr-eng" and ev["reason"] is None
    top = sub(srv, "u-ceo")
    assert top["current_approver_id"] is None
    assert events(srv, "u-ceo", top["id"])[0]["assigned_to"] is None
    b = sub(srv, "u-emp-02")
    items = srv.req("GET", "/approvals", "u-mgr-eng").json()["items"]
    ids = [i["id"] for i in items]
    assert ids == sorted(ids) and a["id"] in ids and b["id"] in ids
    assert all(i["current_approver_id"] == "u-mgr-eng" and i["status"] == "pending" for i in items)
    assert srv.req("GET", "/approvals", "u-emp-03").json() == {"items": []}
    err_of(srv.req("GET", "/approvals"), 401, "unauthenticated", None)


def test_SPEC_002_AC2_approve_within_limit(srv):
    e = sub(srv, "u-emp-01", "4629.62", "EUR")
    r = srv.req("POST", f"/expenses/{e['id']}/approve", "u-mgr-eng")
    assert r.status_code == 200
    j = r.json()
    assert j["status"] == "approved" and j["current_approver_id"] is None
    ev = events(srv, "u-emp-01", e["id"])[-1]
    assert (ev["event"], ev["actor_id"], ev["from_status"], ev["to_status"], ev["assigned_to"]) == (
        "approved", "u-mgr-eng", "pending", "approved", None)
    e2 = sub(srv, "u-emp-01", "5000.00")
    assert srv.req("POST", f"/expenses/{e2['id']}/approve", "u-mgr-eng").json()["status"] == "approved"


def test_SPEC_002_AC3_escalation_chain(srv):
    e = sub(srv, "u-emp-05", "4629.63", "EUR")  # manager u-mgr-fin limit 2500
    r = srv.req("POST", f"/expenses/{e['id']}/approve", "u-mgr-fin").json()
    assert r["status"] == "pending" and r["current_approver_id"] == "u-vp-ops"
    r = srv.req("POST", f"/expenses/{e['id']}/approve", "u-vp-ops").json()
    assert r["status"] == "approved"
    evs = events(srv, "u-emp-05", e["id"])
    assert [x["event"] for x in evs] == ["submitted", "escalated", "approved"]
    assert [x["seq"] for x in evs] == [1, 2, 3]
    assert evs[1]["actor_id"] == "u-mgr-fin" and evs[1]["assigned_to"] == "u-vp-ops"
    z = sub(srv, "u-emp-06", "0.01")
    r = srv.req("POST", f"/expenses/{z['id']}/approve", "u-mgr-zero").json()
    assert r["current_approver_id"] == "u-mgr-eng"
    big = sub(srv, "u-emp-01", "999999999.00")
    for u in ("u-mgr-eng", "u-vp-ops"):
        assert srv.req("POST", f"/expenses/{big['id']}/approve", u).status_code == 200
    before = events(srv, "u-ceo", big["id"])
    err_of(srv.req("POST", f"/expenses/{big['id']}/approve", "u-ceo"), 403, "forbidden", None)
    assert events(srv, "u-ceo", big["id"]) == before


def test_SPEC_002_AC4_reject(srv):
    e = sub(srv, "u-emp-01")
    path = f"/expenses/{e['id']}/reject"
    before = srv.req("GET", f"/expenses/{e['id']}", "u-emp-01").json()
    for kw in [{"json": {}}, {"json": {"reason": ""}}, {"json": {"reason": "   "}},
               {"json": {"reason": None}}, {"json": {"reason": "x" * 501}},
               {"json": {"reason": 7}}]:
        err_of(srv.req("POST", path, "u-mgr-eng", **kw), 422, "validation_error", "reason")
    for kw in [{}, {"content": b"nope"}, {"content": b"[1]"}]:
        err_of(srv.req("POST", path, "u-mgr-eng", **kw), 422, "validation_error", None)
    assert srv.req("GET", f"/expenses/{e['id']}", "u-emp-01").json() == before
    r = srv.req("POST", path, "u-mgr-eng", json={"reason": "  too much "})
    j = r.json()
    assert r.status_code == 200 and j["status"] == "rejected" and j["current_approver_id"] is None
    assert j["rejection_reason"] == "  too much "
    ev = events(srv, "u-emp-01", e["id"])[-1]
    assert ev["event"] == "rejected" and ev["reason"] == "  too much " and ev["assigned_to"] is None


def test_SPEC_002_AC5_forbidden(srv):
    e = sub(srv, "u-emp-01", "6000.00")
    pa, pr = f"/expenses/{e['id']}/approve", f"/expenses/{e['id']}/reject"
    srv.req("POST", pa, "u-mgr-eng")  # escalated to u-vp-ops
    n = len(events(srv, "u-emp-01", e["id"]))
    for u in ("u-emp-01", "u-mgr-eng", "u-ceo"):
        err_of(srv.req("POST", pa, u), 403, "forbidden", None)
        err_of(srv.req("POST", pr, u, json={"reason": "r"}), 403, "forbidden", None)
    err_of(srv.req("POST", pr, "u-ceo", content=b"junk"), 403, "forbidden", None)  # 403 before 422
    assert len(events(srv, "u-emp-01", e["id"])) == n
    nm = sub(srv, "u-ceo")
    err_of(srv.req("POST", f"/expenses/{nm['id']}/approve", "u-ceo"), 403, "forbidden", None)


def test_SPEC_002_AC6_visibility(srv):
    e = sub(srv, "u-emp-01")
    for u in ("u-emp-01", "u-mgr-eng", "u-vp-ops", "u-ceo"):
        assert srv.req("GET", f"/expenses/{e['id']}", u).status_code == 200
        assert srv.req("GET", f"/expenses/{e['id']}/audit", u).status_code == 200
    for u in ("u-emp-02", "u-mgr-zero", "u-mgr-fin"):
        for m, p, kw in [("GET", "", {}), ("GET", "/audit", {}), ("POST", "/approve", {}),
                         ("POST", "/reject", {"json": {"reason": "r"}})]:
            err_of(srv.req(m, f"/expenses/{e['id']}{p}", u, **kw), 404, "not_found", None)
    assert srv.req("GET", f"/expenses/{e['id']}", "u-emp-01").json()["status"] == "pending"
    assert e["id"] not in [i["id"] for i in srv.req("GET", "/expenses", "u-mgr-eng").json()["items"]]


def test_SPEC_002_AC7_final_states(srv):
    a, r_ = sub(srv, "u-emp-01"), sub(srv, "u-emp-01")
    srv.req("POST", f"/expenses/{a['id']}/approve", "u-mgr-eng")
    srv.req("POST", f"/expenses/{r_['id']}/reject", "u-mgr-eng", json={"reason": "no"})
    for e in (a, r_):
        n = len(events(srv, "u-emp-01", e["id"]))
        for u in ("u-mgr-eng", "u-vp-ops"):
            err_of(srv.req("POST", f"/expenses/{e['id']}/approve", u), 409, "invalid_state", None)
            err_of(srv.req("POST", f"/expenses/{e['id']}/reject", u, json={"reason": "x"}),
                   409, "invalid_state", None)
        err_of(srv.req("POST", f"/expenses/{e['id']}/approve", "u-emp-01"), 403, "forbidden", None)
        assert len(events(srv, "u-emp-01", e["id"])) == n
