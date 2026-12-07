import pytest

from test_api import Svc, GOOD  # noqa: F401


@pytest.fixture(scope="module")
def svc(tmp_path_factory):
    s = Svc(str(tmp_path_factory.mktemp("a") / "t.db"))
    yield s
    s.stop()


def sub(svc, uid, amount="100.00", cur="USD"):
    st, e = svc.req("POST", "/expenses", uid, dict(GOOD, amount=amount, currency=cur))
    assert st == 201
    return e


def snap(svc, eid, uid="u-ceo"):
    return svc.req("GET", "/expenses/%d" % eid, uid), svc.req("GET", "/expenses/%d/audit" % eid, uid)


def test_submit_fields(svc):
    e = sub(svc, "u-emp-01")
    assert e["current_approver_id"] == "u-mgr-eng" and e["rejection_reason"] is None
    ev = svc.req("GET", "/expenses/%d/audit" % e["id"], "u-emp-01")[1]["items"][0]
    assert ev["assigned_to"] == "u-mgr-eng" and ev["reason"] is None
    ids = [x["id"] for x in svc.req("GET", "/approvals", "u-mgr-eng")[1]["items"]]
    assert e["id"] in ids and ids == sorted(ids)
    top = sub(svc, "u-ceo")
    assert top["current_approver_id"] is None
    assert svc.req("GET", "/approvals", "u-emp-01")[1] == {"items": []}
    assert svc.req("GET", "/approvals")[0] == 401


def test_approve_within_limit_and_equal(svc):
    e = sub(svc, "u-emp-01", "5000.00")
    st, r = svc.req("POST", "/expenses/%d/approve" % e["id"], "u-mgr-eng")
    assert st == 200 and r["status"] == "pending" and r["current_approver_id"] == "u-vp-ops"
    st, r = svc.req("POST", "/expenses/%d/approve" % e["id"], "u-vp-ops")
    assert st == 200 and r["status"] == "approved" and r["current_approver_id"] is None
    ev = svc.req("GET", "/expenses/%d/audit" % e["id"], "u-emp-01")[1]["items"][-1]
    assert (ev["seq"], ev["event"], ev["actor_id"], ev["from_status"], ev["to_status"], ev["assigned_to"]) == \
        (3, "approved", "u-vp-ops", "pending", "approved", None)
    assert e["id"] not in [x["id"] for x in svc.req("GET", "/approvals", "u-mgr-eng")[1]["items"]]


def test_escalation_chain(svc):
    e = sub(svc, "u-emp-01", "6000.00")
    i = e["id"]
    st, r = svc.req("POST", "/expenses/%d/approve" % i, "u-mgr-eng")
    assert st == 200 and r["status"] == "pending" and r["current_approver_id"] == "u-vp-ops"
    # already-escalated manager, and a higher manager not yet reached
    assert svc.req("POST", "/expenses/%d/approve" % i, "u-mgr-eng")[0] == 403
    assert svc.req("POST", "/expenses/%d/approve" % i, "u-ceo")[0] == 403
    r = svc.req("POST", "/expenses/%d/approve" % i, "u-vp-ops")[1]
    assert r["status"] == "pending" and r["current_approver_id"] == "u-ceo"
    assert svc.req("POST", "/expenses/%d/approve" % i, "u-ceo")[1]["status"] == "approved"
    evs = svc.req("GET", "/expenses/%d/audit" % i, "u-ceo")[1]["items"]
    assert [(x["event"], x["assigned_to"]) for x in evs] == \
        [("submitted", "u-mgr-eng"), ("escalated", "u-vp-ops"), ("first_approval", "u-ceo"), ("approved", None)]
    ats = [x["at"] for x in evs]
    assert ats == sorted(ats)


def test_exact_amount_over_limit_escalates(svc):
    # 4629.63 EUR = 5000.0004 USD > 5000.00 although displayed as 5000.00
    e = sub(svc, "u-emp-01", "4629.63", "EUR")
    assert e["amount_usd"] == "5000.00"
    r = svc.req("POST", "/expenses/%d/approve" % e["id"], "u-mgr-eng")[1]
    assert r["status"] == "pending" and r["current_approver_id"] == "u-vp-ops"


def test_zero_limit_and_top_without_manager(svc):
    e = sub(svc, "u-emp-06", "1.00")
    assert e["current_approver_id"] == "u-mgr-zero"
    r = svc.req("POST", "/expenses/%d/approve" % e["id"], "u-mgr-zero")[1]
    assert r["current_approver_id"] == "u-mgr-eng"
    e = sub(svc, "u-vp-ops", "200000.00")
    assert e["current_approver_id"] == "u-ceo"
    before = snap(svc, e["id"])
    st, b = svc.req("POST", "/expenses/%d/approve" % e["id"], "u-ceo")
    assert st == 403 and b["error"]["code"] == "forbidden" and b["error"]["field"] is None
    assert snap(svc, e["id"]) == before
    assert svc.req("POST", "/expenses/%d/reject" % e["id"], "u-ceo", {"reason": "too much"})[1]["status"] == "rejected"


def test_reject(svc):
    e = sub(svc, "u-emp-01", "9000.00")
    i = e["id"]
    before = snap(svc, i)
    for body, field in (({}, "reason"), ({"reason": ""}, "reason"), ({"reason": "  "}, "reason"),
                        ({"reason": 3}, "reason"), ({"reason": "x" * 501}, "reason")):
        st, b = svc.req("POST", "/expenses/%d/reject" % i, "u-mgr-eng", body)
        assert st == 422 and b["error"]["field"] == field
    for raw in (b"", b"nope", b"[]"):
        st, b = svc.req("POST", "/expenses/%d/reject" % i, "u-mgr-eng", raw=raw)
        assert st == 422 and b["error"]["field"] is None
    assert snap(svc, i) == before
    st, r = svc.req("POST", "/expenses/%d/reject" % i, "u-mgr-eng", {"reason": " too big "})
    assert st == 200 and r["status"] == "rejected" and r["current_approver_id"] is None
    assert r["rejection_reason"] == " too big "
    ev = svc.req("GET", "/expenses/%d/audit" % i, "u-emp-01")[1]["items"][-1]
    assert ev["event"] == "rejected" and ev["reason"] == " too big " and ev["assigned_to"] is None
    for act in ("approve", "reject"):
        st, b = svc.req("POST", "/expenses/%d/%s" % (i, act), "u-mgr-eng", {"reason": "again"})
        assert st == 409 and b["error"]["code"] == "invalid_state"
        assert svc.req("POST", "/expenses/%d/%s" % (i, act), "u-emp-01", {"reason": "x"})[0] == 403


def test_check_order_and_visibility(svc):
    e = sub(svc, "u-emp-01")
    i = e["id"]
    assert svc.req("POST", "/expenses/%d/reject" % i, "u-emp-01", raw=b"x")[0] == 403
    assert svc.req("POST", "/expenses/%d/reject" % i, "u-vp-ops", raw=b"x")[0] == 403
    assert svc.req("POST", "/expenses/%d/approve" % i, "u-emp-01")[0] == 403
    for uid in ("u-emp-02", "u-mgr-fin", "u-emp-05"):
        st, b = svc.req("POST", "/expenses/%d/approve" % i, uid)
        assert st == 404 and b["error"]["code"] == "not_found"
        assert svc.req("GET", "/expenses/%d" % i, uid)[0] == 404
        assert svc.req("GET", "/expenses/%d/audit" % i, uid)[0] == 404
    for bad in ("abc", "0", "07", "9999"):
        assert svc.req("POST", "/expenses/%s/approve" % bad, "u-ceo")[0] == 404
    assert svc.req("POST", "/expenses/%d/approve" % i)[0] == 401
    for uid in ("u-mgr-eng", "u-vp-ops", "u-ceo"):
        assert svc.req("GET", "/expenses/%d" % i, uid)[0] == 200
        assert svc.req("GET", "/expenses/%d/audit" % i, uid)[0] == 200
    assert i not in [x["id"] for x in svc.req("GET", "/expenses", "u-ceo")[1]["items"]]


def test_no_manager_expense_unapprovable(svc):
    e = sub(svc, "u-ceo")
    assert svc.req("POST", "/expenses/%d/approve" % e["id"], "u-ceo")[0] == 403  # submitter
    assert svc.req("POST", "/expenses/%d/approve" % e["id"], "u-emp-01")[0] == 404


def test_restart_keeps_approvals(tmp_path):
    s = Svc(str(tmp_path / "r.db"))
    try:
        e = sub(s, "u-emp-01", "6000.00")
        s.req("POST", "/expenses/%d/approve" % e["id"], "u-mgr-eng")
        s.stop()
        s.start()
        assert s.req("GET", "/expenses/%d" % e["id"], "u-emp-01")[1]["current_approver_id"] == "u-vp-ops"
        assert len(s.req("GET", "/approvals", "u-vp-ops")[1]["items"]) == 1
    finally:
        s.stop()
