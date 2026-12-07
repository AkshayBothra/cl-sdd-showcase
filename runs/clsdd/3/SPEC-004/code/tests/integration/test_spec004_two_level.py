"""SPEC-004 integration tests over HTTP (fresh DB per module).

Test IDs: SPEC-004-AC1 .. SPEC-004-AC7.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_http import Server, VALID, err_of  # noqa: E402


@pytest.fixture(scope="module")
def srv(tmp_path_factory):
    s = Server(tmp_path_factory.mktemp("db4") / "t.db").start()
    yield s
    s.stop()


def sub(srv, user, amount, cur="USD"):
    r = srv.req("POST", "/expenses", user, json=dict(VALID, amount=amount, currency=cur))
    assert r.status_code == 201, r.text
    return r.json()


def act(srv, user, eid, what="approve", **kw):
    return srv.req("POST", f"/expenses/{eid}/{what}", user, **kw)


def get(srv, user, eid):
    return srv.req("GET", f"/expenses/{eid}", user).json()


def hist(srv, user, eid):
    return srv.req("GET", f"/expenses/{eid}/audit", user).json()["items"]


def test_SPEC_004_AC1_approvals_required_at_submission(srv):
    for amount, cur, need in (("1000.00", "USD", 2), ("925.93", "EUR", 2),
                              ("999.99", "USD", 1), ("925.92", "EUR", 1)):
        e = sub(srv, "u-emp-01", amount, cur)
        assert e["approvals"] == [] and e["approvals_required"] == need
        assert get(srv, "u-emp-01", e["id"])["approvals_required"] == need
        assert srv.req("GET", "/expenses", "u-emp-01").json()["items"][-1]["approvals_required"] == need
        act(srv, "u-mgr-eng", e["id"])
        assert get(srv, "u-mgr-eng", e["id"])["approvals_required"] == need


def test_SPEC_004_AC2_first_approval(srv):
    e = sub(srv, "u-emp-01", "1500.00")
    j = act(srv, "u-mgr-eng", e["id"]).json()
    assert j["status"] == "pending" and j["approvals"] == ["u-mgr-eng"]
    assert j["current_approver_id"] == "u-vp-ops"
    ev = hist(srv, "u-emp-01", e["id"])[-1]
    assert (ev["seq"], ev["event"], ev["actor_id"], ev["from_status"], ev["to_status"],
            ev["assigned_to"]) == (2, "first_approval", "u-mgr-eng", "pending", "pending", "u-vp-ops")
    assert e["id"] in [i["id"] for i in srv.req("GET", "/approvals", "u-vp-ops").json()["items"]]


def test_SPEC_004_AC3_second_approval(srv):
    e = sub(srv, "u-emp-01", "1500.00")
    act(srv, "u-mgr-eng", e["id"])
    j = act(srv, "u-vp-ops", e["id"]).json()
    assert j["status"] == "approved" and j["current_approver_id"] is None
    assert j["approvals"] == ["u-mgr-eng", "u-vp-ops"]
    ev = hist(srv, "u-emp-01", e["id"])
    assert [x["event"] for x in ev] == ["submitted", "first_approval", "approved"]
    assert (ev[2]["actor_id"], ev[2]["assigned_to"]) == ("u-vp-ops", None)
    for who in ("u-mgr-eng", "u-vp-ops", "u-ceo"):
        err_of(act(srv, who, e["id"]), 409, "invalid_state", None)
        err_of(act(srv, who, e["id"], "reject", json={"reason": "r"}), 409, "invalid_state", None)


def test_SPEC_004_AC4_escalation_is_not_an_approval(srv):
    e = sub(srv, "u-emp-05", "3000.00")  # manager u-mgr-fin, limit 2500
    j = act(srv, "u-mgr-fin", e["id"]).json()
    assert j["status"] == "pending" and j["current_approver_id"] == "u-vp-ops"
    assert j["approvals"] == []
    assert hist(srv, "u-emp-05", e["id"])[-1]["event"] == "escalated"
    j = act(srv, "u-vp-ops", e["id"]).json()
    assert j["approvals"] == ["u-vp-ops"] and j["current_approver_id"] == "u-ceo"
    assert act(srv, "u-ceo", e["id"]).json()["approvals"] == ["u-vp-ops", "u-ceo"]


def test_SPEC_004_AC5_first_approver_and_reject_after_first(srv):
    e = sub(srv, "u-emp-01", "1500.00")
    act(srv, "u-mgr-eng", e["id"])
    snap = (get(srv, "u-emp-01", e["id"]), hist(srv, "u-emp-01", e["id"]))
    err_of(act(srv, "u-mgr-eng", e["id"]), 403, "forbidden", None)
    err_of(act(srv, "u-mgr-eng", e["id"], "reject", json={"reason": "r"}), 403, "forbidden", None)
    err_of(act(srv, "u-ceo", e["id"]), 403, "forbidden", None)  # higher, out of turn
    assert (get(srv, "u-emp-01", e["id"]), hist(srv, "u-emp-01", e["id"])) == snap
    j = act(srv, "u-vp-ops", e["id"], "reject", json={"reason": "no"}).json()
    assert j["status"] == "rejected" and j["approvals"] == ["u-mgr-eng"]


def test_SPEC_004_AC6_within_limit_without_manager_refused(srv):
    # u-vp-ops submits: current approver is u-ceo (within limit, no manager)
    e = sub(srv, "u-vp-ops", "1500.00")
    assert e["current_approver_id"] == "u-ceo"
    snap = (get(srv, "u-ceo", e["id"]), hist(srv, "u-ceo", e["id"]))
    err_of(act(srv, "u-ceo", e["id"]), 403, "forbidden", None)
    assert (get(srv, "u-ceo", e["id"]), hist(srv, "u-ceo", e["id"])) == snap
    assert snap[0]["status"] == "pending" and snap[0]["approvals"] == []
    assert act(srv, "u-ceo", e["id"], "reject", json={"reason": "x"}).json()["status"] == "rejected"


def test_SPEC_004_AC7_single_approval_expense(srv):
    e = sub(srv, "u-emp-01", "999.99")
    j = act(srv, "u-mgr-eng", e["id"]).json()
    assert j["status"] == "approved" and j["approvals"] == ["u-mgr-eng"]
    assert j["approvals_required"] == 1
    assert [x["event"] for x in hist(srv, "u-emp-01", e["id"])] == ["submitted", "approved"]
