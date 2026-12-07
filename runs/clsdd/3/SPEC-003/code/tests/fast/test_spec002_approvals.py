"""SPEC-002 fast tests: pure approval rules and in-process service."""
import json
import os
from decimal import Decimal

import pytest

from app import approvals
from app.server import ApiError, Service
from app.store import Store

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
with open(os.path.join(ROOT, "seed", "org.json"), encoding="utf-8") as _f:
    SEED = json.load(_f)
USERS = {u["id"]: u for u in SEED["users"]}
FX = SEED["fx_to_usd"]


@pytest.fixture
def svc(tmp_path):
    return Service(Store(str(tmp_path / "t.db")), USERS, FX)


def submit(svc, user, amount="100.00", cur="USD"):
    body = {"amount": amount, "currency": cur, "category": "travel", "description": "d"}
    return svc.handle("POST", "/expenses", {"X-User-Id": user}, json.dumps(body).encode())[1]


def act(svc, user, eid, action, body=b""):
    return svc.handle("POST", f"/expenses/{eid}/{action}", {"X-User-Id": user}, body)


def test_SPEC_002_AC1_routing_and_events(svc):
    e = submit(svc, "u-emp-01")
    assert e["current_approver_id"] == "u-mgr-eng" and e["rejection_reason"] is None
    ev = svc.store.events(e["id"])[0]
    assert ev["assigned_to"] == "u-mgr-eng" and ev["reason"] is None
    top = submit(svc, "u-ceo")
    assert top["current_approver_id"] is None
    assert svc.store.events(top["id"])[0]["assigned_to"] is None
    st, body = svc.handle("GET", "/approvals", {"X-User-Id": "u-mgr-eng"}, b"")
    assert st == 200 and [i["id"] for i in body["items"]] == [e["id"]]


def test_SPEC_002_AC2_within_limit_boundary():
    lim = "5000.00"
    assert approvals.within_limit(Decimal("5000.00"), lim)
    assert not approvals.within_limit(Decimal("5000.01"), lim)
    assert approvals.within_limit(approvals.exact_usd("4629.62", FX["EUR"]), lim)
    assert not approvals.within_limit(approvals.exact_usd("4629.63", FX["EUR"]), lim)


def test_SPEC_002_AC2_approve_in_service(svc):
    e = submit(svc, "u-emp-01", "5000.00")
    st, out = act(svc, "u-mgr-eng", e["id"], "approve")
    assert st == 200 and out["status"] == "approved" and out["current_approver_id"] is None
    ev = svc.store.events(e["id"])[-1]
    assert (ev["event"], ev["actor_id"], ev["from_status"], ev["to_status"], ev["assigned_to"]) == (
        "approved", "u-mgr-eng", "pending", "approved", None)


def test_SPEC_002_AC3_exact_amount_escalates(svc):
    e = submit(svc, "u-emp-01", "4629.63", "EUR")
    assert e["amount_usd"] == "5000.00"
    st, out = act(svc, "u-mgr-eng", e["id"], "approve")
    assert out["status"] == "pending" and out["current_approver_id"] == "u-vp-ops"
    assert svc.store.events(e["id"])[-1]["event"] == "escalated"


def test_SPEC_002_AC3_zero_limit_and_no_manager(svc):
    e = submit(svc, "u-emp-06", "1.00")
    _, out = act(svc, "u-mgr-zero", e["id"], "approve")
    assert out["current_approver_id"] == "u-mgr-eng"
    big = submit(svc, "u-emp-01", "999999999.00")
    for u in ("u-mgr-eng", "u-vp-ops"):
        r = act(svc, u, big["id"], "approve")
    assert r[1]["status"] == "pending" and r[1]["current_approver_id"] == "u-ceo"
    # u-ceo limit 100000 < 999999999 and has no manager -> 403
    with pytest.raises(ApiError) as x:
        act(svc, "u-ceo", big["id"], "approve")
    assert x.value.status == 403
    assert len(svc.store.events(big["id"])) == 3


def test_SPEC_002_AC4_reject_reason_validation(svc):
    e = submit(svc, "u-emp-01")
    cases = [(b"{}", "reason"), (b'{"reason": ""}', "reason"), (b'{"reason": "  "}', "reason"),
             (b'{"reason": null}', "reason"), (json.dumps({"reason": "x" * 501}).encode(), "reason"),
             (b'{"reason": 5}', "reason"), (b"", None), (b"[]", None), (b"x", None)]
    for body, field in cases:
        with pytest.raises(ApiError) as x:
            act(svc, "u-mgr-eng", e["id"], "reject", body)
        assert (x.value.status, x.value.field) == (422, field)
    assert len(svc.store.events(e["id"])) == 1
    _, out = act(svc, "u-mgr-eng", e["id"], "reject", b'{"reason": " ok "}')
    assert out["status"] == "rejected" and out["rejection_reason"] == " ok "
    assert svc.store.events(e["id"])[-1]["reason"] == " ok "


def test_SPEC_002_AC5_forbidden_cases(svc):
    e = submit(svc, "u-emp-01", "6000.00")
    act(svc, "u-mgr-eng", e["id"], "approve")  # escalate to vp
    for u in ("u-emp-01", "u-mgr-eng", "u-ceo"):
        with pytest.raises(ApiError) as x:
            act(svc, u, e["id"], "approve")
        assert x.value.status == 403 and x.value.code == "forbidden"
    assert len(svc.store.events(e["id"])) == 2


def test_SPEC_002_AC6_visibility(svc):
    assert approvals.chain(USERS, "u-emp-01") == ["u-mgr-eng", "u-vp-ops", "u-ceo"]
    e = submit(svc, "u-emp-01")
    for u in ("u-emp-01", "u-mgr-eng", "u-ceo"):
        assert svc.handle("GET", f"/expenses/{e['id']}", {"X-User-Id": u}, b"")[0] == 200
    for u in ("u-emp-02", "u-mgr-zero", "u-mgr-fin"):
        with pytest.raises(ApiError) as x:
            svc.handle("GET", f"/expenses/{e['id']}/audit", {"X-User-Id": u}, b"")
        assert x.value.status == 404
    assert svc.handle("GET", "/expenses", {"X-User-Id": "u-mgr-eng"}, b"")[1]["items"] == []


def test_SPEC_002_AC7_final_is_final(svc):
    e = submit(svc, "u-emp-01")
    act(svc, "u-mgr-eng", e["id"], "approve")
    for action in ("approve", "reject"):
        with pytest.raises(ApiError) as x:
            act(svc, "u-mgr-eng", e["id"], action, b'{"reason":"r"}')
        assert (x.value.status, x.value.code) == (409, "invalid_state")
