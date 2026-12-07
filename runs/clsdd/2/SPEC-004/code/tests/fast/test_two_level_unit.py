from app.store import Store

FX = {"USD": "1", "EUR": "1.0800"}
USERS = {
    "ceo": {"manager_id": None, "approval_limit_usd": "100000.00"},
    "vp": {"manager_id": "ceo", "approval_limit_usd": "20000.00"},
    "mgr": {"manager_id": "vp", "approval_limit_usd": "5000.00"},
    "low": {"manager_id": "mgr", "approval_limit_usd": "10.00"},
    "emp": {"manager_id": "low", "approval_limit_usd": "0"},
    "emp2": {"manager_id": "mgr", "approval_limit_usd": "0"},
}


def store():
    return Store(":memory:", FX, USERS, "1000.00")


def req(s, amount, cur="USD"):
    return s.create("emp2", amount, cur, "other", "x")


def test_SPEC_004_AC1_threshold_exact_amount_boundaries():
    s = store()
    got = [req(s, a, c) for a, c in
           [("1000.00", "USD"), ("999.99", "USD"), ("925.93", "EUR"), ("925.92", "EUR")]]
    assert [e["approvals_required"] for e in got] == [2, 1, 2, 1]
    assert all(e["approvals"] == [] for e in got)
    assert s.get(got[0]["id"], "emp2")["approvals_required"] == 2


def test_SPEC_004_AC2_first_approval():
    s = store()
    e = req(s, "1500.00")
    out, err = s.act(e["id"], "mgr", "approve")
    assert err is None and out["status"] == "pending"
    assert out["approvals"] == ["mgr"] and out["current_approver_id"] == "vp"
    ev = s.audit(e["id"], "emp2")[-1]
    assert (ev["event"], ev["actor_id"], ev["from_status"], ev["to_status"], ev["assigned_to"]) == (
        "first_approval", "mgr", "pending", "pending", "vp")


def test_SPEC_004_AC3_second_approval_finalises():
    s = store()
    e = req(s, "1500.00")
    s.act(e["id"], "mgr", "approve")
    out, err = s.act(e["id"], "vp", "approve")
    assert err is None and out["status"] == "approved" and out["current_approver_id"] is None
    assert out["approvals"] == ["mgr", "vp"]
    ev = s.audit(e["id"], "emp2")[-1]
    assert (ev["event"], ev["actor_id"], ev["assigned_to"]) == ("approved", "vp", None)
    assert s.act(e["id"], "vp", "approve")[1][:2] == (409, "invalid_state")
    assert s.act(e["id"], "vp", "reject")[1][:2] == (409, "invalid_state")


def test_SPEC_004_AC4_escalation_is_not_an_approval():
    s = store()
    e = req(s, "6000.00")
    out, err = s.act(e["id"], "mgr", "approve")
    assert err is None and out["status"] == "pending" and out["approvals"] == []
    assert out["current_approver_id"] == "vp"
    assert s.audit(e["id"], "emp2")[-1]["event"] == "escalated"


def test_SPEC_004_AC4_second_approver_over_limit_escalates():
    s = store()
    e = s.create("emp", "6000.00", "USD", "other", "x")  # low(10) -> mgr(5000) -> vp
    assert s.act(e["id"], "low", "approve")[0]["current_approver_id"] == "mgr"
    assert s.act(e["id"], "mgr", "approve")[0]["current_approver_id"] == "vp"
    out, _ = s.act(e["id"], "vp", "approve")  # first approval, within limit
    assert out["approvals"] == ["vp"] and out["current_approver_id"] == "ceo"
    out, _ = s.act(e["id"], "ceo", "approve")
    assert out["status"] == "approved" and out["approvals"] == ["vp", "ceo"]


def test_SPEC_004_AC5_first_approver_refused_and_reject_keeps_approvals():
    s = store()
    e = req(s, "1500.00")
    s.act(e["id"], "mgr", "approve")
    before = (s.get(e["id"], "emp2"), s.audit(e["id"], "emp2"))
    assert s.act(e["id"], "mgr", "approve")[1][:2] == (403, "forbidden")
    assert s.act(e["id"], "mgr", "reject", lambda: "no")[1][:2] == (403, "forbidden")
    assert s.act(e["id"], "ceo", "approve")[1][:2] == (403, "forbidden")
    assert before == (s.get(e["id"], "emp2"), s.audit(e["id"], "emp2"))
    out, _ = s.act(e["id"], "vp", "reject", lambda: "no")
    assert out["status"] == "rejected" and out["approvals"] == ["mgr"]


def test_SPEC_004_AC6_within_limit_without_manager_refused():
    s = store()
    e = s.create("vp", "1500.00", "USD", "other", "x")  # current approver: ceo, no manager
    before = (s.get(e["id"], "vp"), s.audit(e["id"], "vp"))
    assert s.act(e["id"], "ceo", "approve")[1][:2] == (403, "forbidden")
    assert before == (s.get(e["id"], "vp"), s.audit(e["id"], "vp"))
    assert s.act(e["id"], "ceo", "reject", lambda: "no")[0]["status"] == "rejected"


def test_SPEC_004_AC7_single_approval_expense():
    s = store()
    e = req(s, "999.99")
    out, _ = s.act(e["id"], "mgr", "approve")
    assert out["status"] == "approved" and out["approvals"] == ["mgr"]
    assert out["approvals_required"] == 1
    assert s.audit(e["id"], "emp2")[-1]["event"] == "approved"
