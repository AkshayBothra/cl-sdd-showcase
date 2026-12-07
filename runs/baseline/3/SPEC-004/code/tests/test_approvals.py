import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_api import Client, free_port, start  # noqa: E402


def exp(amount="100.00", currency="USD"):
    return {"amount": amount, "currency": currency, "category": "travel", "description": "t"}


@pytest.fixture(scope="module")
def c(tmp_path_factory):
    db = tmp_path_factory.mktemp("a") / "a.db"
    port = free_port()
    proc = start(db, port)
    yield Client(port)
    proc.kill()
    proc.wait()


def submit(c, user="u-emp-01", **kw):
    s, b = c.call("POST", "/expenses", user=user, body=exp(**kw))
    assert s == 201
    return b["id"], b


def act(c, user, i, what, body=None, raw=None):
    return c.call("POST", "/expenses/%s/%s" % (i, what), user=user, body=body, raw=raw)


def assert_err(r, status, code, field=None):
    assert r[0] == status and r[1]["error"]["code"] == code and r[1]["error"]["field"] == field


def snapshot(c, user, i):
    return c.call("GET", "/expenses/%d" % i, user=user), c.call("GET", "/expenses/%d/audit" % i, user=user)


def test_routing_and_approvals_list(c):
    i, b = submit(c)
    assert b["current_approver_id"] == "u-mgr-eng" and b["rejection_reason"] is None
    ev = c.call("GET", "/expenses/%d/audit" % i)[1]["items"][0]
    assert ev["assigned_to"] == "u-mgr-eng" and ev["reason"] is None
    s, a = c.call("GET", "/approvals", user="u-mgr-eng")
    ids = [x["id"] for x in a["items"]]
    assert s == 200 and i in ids and ids == sorted(ids)
    assert all(x["status"] == "pending" and x["current_approver_id"] == "u-mgr-eng" for x in a["items"])
    assert c.call("GET", "/approvals", user="u-emp-01")[1] == {"items": []}
    assert c.call("GET", "/approvals", user=None)[0] == 401


def test_no_manager(c):
    i, b = submit(c, user="u-ceo")
    assert b["current_approver_id"] is None
    assert c.call("GET", "/expenses/%d/audit" % i, user="u-ceo")[1]["items"][0]["assigned_to"] is None
    before = snapshot(c, "u-ceo", i)
    for w in ("approve", "reject"):
        assert_err(act(c, "u-ceo", i, w, {"reason": "x"}), 403, "forbidden")
    assert snapshot(c, "u-ceo", i) == before


@pytest.mark.parametrize("amount,cur,expected", [
    ("5000.00", "USD", "first"), ("5000.01", "USD", "pending"),
    ("4629.62", "EUR", "first"), ("4629.63", "EUR", "pending")])
def test_limit_boundary(c, amount, cur, expected):
    i, _ = submit(c, amount=amount, currency=cur)
    s, b = act(c, "u-mgr-eng", i, "approve")
    # SPEC-004: amounts here are >= threshold; a within-limit approval is the first of two
    assert s == 200 and b["status"] == "pending"
    ev = c.call("GET", "/expenses/%d/audit" % i)[1]["items"][-1]
    if expected == "first":
        assert b["current_approver_id"] == "u-vp-ops" and b["approvals"] == ["u-mgr-eng"]
        assert (ev["seq"], ev["event"], ev["actor_id"], ev["from_status"], ev["to_status"],
                ev["assigned_to"]) == (2, "first_approval", "u-mgr-eng", "pending", "pending", "u-vp-ops")
    else:
        assert b["current_approver_id"] == "u-vp-ops"
        assert (ev["event"], ev["actor_id"], ev["assigned_to"], ev["to_status"]) == (
            "escalated", "u-mgr-eng", "u-vp-ops", "pending")


def test_zero_limit_escalates_and_climb(c):
    i, _ = submit(c, user="u-emp-06", amount="1.00")
    s, b = act(c, "u-mgr-zero", i, "approve")
    assert s == 200 and b["status"] == "pending" and b["current_approver_id"] == "u-mgr-eng"
    s, b = act(c, "u-mgr-eng", i, "approve")
    assert b["status"] == "approved"
    evs = c.call("GET", "/expenses/%d/audit" % i, user="u-emp-06")[1]["items"]
    assert [e["event"] for e in evs] == ["submitted", "escalated", "approved"]
    assert [e["seq"] for e in evs] == [1, 2, 3]
    assert all(evs[k]["at"] <= evs[k + 1]["at"] for k in range(2))
    assert c.call("GET", "/expenses/%d" % i, user="u-ceo")[0] == 200


def test_top_not_within_limit(c):
    i, _ = submit(c, amount="150000.00")
    act(c, "u-mgr-eng", i, "approve")
    act(c, "u-vp-ops", i, "approve")
    before = snapshot(c, "u-ceo", i)
    assert before[0][1]["current_approver_id"] == "u-ceo"
    assert_err(act(c, "u-ceo", i, "approve"), 403, "forbidden")
    assert snapshot(c, "u-ceo", i) == before
    s, b = act(c, "u-ceo", i, "reject", {"reason": "too much"})
    assert s == 200 and b["status"] == "rejected"


def test_reject(c):
    i, _ = submit(c, amount="999999.00")
    s, b = act(c, "u-mgr-eng", i, "reject", {"reason": "  no  "})
    assert s == 200 and b["status"] == "rejected" and b["current_approver_id"] is None
    assert b["rejection_reason"] == "  no  "
    ev = c.call("GET", "/expenses/%d/audit" % i)[1]["items"][-1]
    assert (ev["event"], ev["reason"], ev["assigned_to"], ev["to_status"]) == ("rejected", "  no  ", None, "rejected")
    assert i not in [x["id"] for x in c.call("GET", "/approvals", user="u-mgr-eng")[1]["items"]]


@pytest.mark.parametrize("body,raw,field", [
    ({}, None, "reason"), ({"reason": ""}, None, "reason"), ({"reason": "   "}, None, "reason"),
    ({"reason": None}, None, "reason"), ({"reason": "a" * 501}, None, "reason"),
    ({"reason": 5}, None, "reason"), (None, b"", None), (None, b"nope", None), (None, b"[1]", None)])
def test_bad_reason(c, body, raw, field):
    i, _ = submit(c)
    before = snapshot(c, "u-emp-01", i)
    assert_err(act(c, "u-mgr-eng", i, "reject", body, raw), 422, "validation_error", field)
    assert snapshot(c, "u-emp-01", i) == before
    assert act(c, "u-mgr-eng", i, "reject", {"reason": "a" * 500})[0] == 200


def test_forbidden_cases(c):
    i, _ = submit(c, amount="6000.00")
    before = snapshot(c, "u-emp-01", i)
    for w in ("approve", "reject"):
        assert_err(act(c, "u-emp-01", i, w, {"reason": "x"}), 403, "forbidden")  # submitter
        assert_err(act(c, "u-vp-ops", i, w, {"reason": "x"}), 403, "forbidden")  # not reached yet
        assert_err(act(c, "u-ceo", i, w, {"reason": "x"}), 403, "forbidden")
        assert_err(act(c, "u-vp-ops", i, w, raw=b"junk"), 403, "forbidden")  # before 422
    assert snapshot(c, "u-emp-01", i) == before
    act(c, "u-mgr-eng", i, "approve")  # escalate
    for w in ("approve", "reject"):
        assert_err(act(c, "u-mgr-eng", i, w, {"reason": "x"}), 403, "forbidden")


def test_final_states(c):
    for how in ("approve", "reject"):
        i, _ = submit(c)
        assert act(c, "u-mgr-eng", i, how, {"reason": "r"})[0] == 200
        before = snapshot(c, "u-emp-01", i)
        for w in ("approve", "reject"):
            for who in ("u-mgr-eng", "u-vp-ops", "u-ceo"):
                assert_err(act(c, who, i, w, {"reason": "r"}), 409, "invalid_state")
            assert_err(act(c, "u-emp-01", i, w, {"reason": "r"}), 403, "forbidden")
        assert snapshot(c, "u-emp-01", i) == before


def test_visibility(c):
    i, _ = submit(c, user="u-emp-01")
    for u in ("u-emp-01", "u-mgr-eng", "u-vp-ops", "u-ceo"):
        assert c.call("GET", "/expenses/%d" % i, user=u)[0] == 200
        assert c.call("GET", "/expenses/%d/audit" % i, user=u)[0] == 200
    before = snapshot(c, "u-emp-01", i)
    for u in ("u-emp-02", "u-mgr-fin", "u-mgr-zero", "u-emp-05"):
        assert_err(c.call("GET", "/expenses/%d" % i, user=u), 404, "not_found")
        assert_err(c.call("GET", "/expenses/%d/audit" % i, user=u), 404, "not_found")
        assert_err(act(c, u, i, "approve"), 404, "not_found")
        assert_err(act(c, u, i, "reject", {"reason": "x"}), 404, "not_found")
    assert_err(act(c, "u-ceo", 99999, "approve"), 404, "not_found")
    assert_err(act(c, "u-ceo", "abc", "reject", {"reason": "x"}), 404, "not_found")
    assert act(c, None, i, "approve")[0] == 401
    assert snapshot(c, "u-emp-01", i) == before
    assert c.call("GET", "/expenses", user="u-mgr-eng")[1] == {"items": []}


def test_restart_persists_approvals(tmp_path):
    db, port = tmp_path / "p.db", free_port()
    p = start(db, port)
    try:
        cl = Client(port)
        i, _ = submit(cl, amount="6000.00")
        act(cl, "u-mgr-eng", i, "approve")
    finally:
        p.kill()
        p.wait()
    p = start(db, port)
    try:
        cl = Client(port)
        assert cl.call("GET", "/expenses/%d" % i)[1]["current_approver_id"] == "u-vp-ops"
        assert len(cl.call("GET", "/expenses/%d/audit" % i)[1]["items"]) == 2
    finally:
        p.kill()
        p.wait()
