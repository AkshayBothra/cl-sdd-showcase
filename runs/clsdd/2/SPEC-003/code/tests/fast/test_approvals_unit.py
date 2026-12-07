import json

from app.server import parse_reason
from app.store import Store, within_limit

FX = {"USD": "1", "EUR": "1.0800"}
USERS = {
    "ceo": {"manager_id": None, "approval_limit_usd": "100.00"},
    "vp": {"manager_id": "ceo", "approval_limit_usd": "50.00"},
    "mgr": {"manager_id": "vp", "approval_limit_usd": "5000.00"},
    "emp": {"manager_id": "mgr", "approval_limit_usd": "0"},
    "peer": {"manager_id": "mgr", "approval_limit_usd": "0"},
}


def test_SPEC_002_AC2_within_limit_equal_is_within():
    assert within_limit("5000.00", "1", "5000.00")
    assert within_limit("4629.62", FX["EUR"], "5000.00")  # exact 4999.9896


def test_SPEC_002_AC3_within_limit_one_cent_above_and_rounding_trap():
    assert not within_limit("5000.01", "1", "5000.00")
    # exact 5000.0004: displayed amount_usd is "5000.00" but it is NOT within limit
    assert not within_limit("4629.63", FX["EUR"], "5000.00")
    assert not within_limit("0.01", "1", "0")


def test_SPEC_002_AC6_management_chain_from_seed():
    s = Store(":memory:", FX, USERS)
    assert s.chain("emp") == ["mgr", "vp", "ceo"]
    assert s.chain("ceo") == []
    assert "emp" not in s.chain("emp")
    e = s.create("emp", "1.00", "USD", "other", "x")
    assert s.get(e["id"], "emp") and s.get(e["id"], "ceo") and s.get(e["id"], "vp")
    assert s.get(e["id"], "peer") is None  # peer: not in chain


def test_SPEC_002_AC1_routing_in_store():
    s = Store(":memory:", FX, USERS)
    assert s.create("emp", "1.00", "USD", "other", "x")["current_approver_id"] == "mgr"
    top = s.create("ceo", "1.00", "USD", "other", "x")
    assert top["current_approver_id"] is None and top["rejection_reason"] is None
    assert s.audit(top["id"], "ceo")[0]["assigned_to"] is None


def test_SPEC_002_AC4_reason_validation():
    ok = lambda v: parse_reason(json.dumps(v).encode())
    assert ok({"reason": " ok "}) == " ok "
    assert ok({"reason": "é" * 500}) == "é" * 500
    for bad in ({}, {"reason": ""}, {"reason": "   "}, {"reason": None}, {"reason": "a" * 501},
                {"reason": 5}):
        assert ok(bad)[0] == "reason"
    for raw in (b"", b"not json", b"[]", b'"x"'):
        assert parse_reason(raw)[0] is None


def test_SPEC_002_AC7_final_expense_conflicts_in_store():
    s = Store(":memory:", FX, USERS)
    e = s.create("emp", "1.00", "USD", "other", "x")
    assert s.act(e["id"], "mgr", "approve")[0]["status"] == "approved"
    assert s.act(e["id"], "mgr", "approve")[1][:2] == (409, "invalid_state")
    assert s.act(e["id"], "emp", "approve")[1][:2] == (403, "forbidden")  # submitter check first
