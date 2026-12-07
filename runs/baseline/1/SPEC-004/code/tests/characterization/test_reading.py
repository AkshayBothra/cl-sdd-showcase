"""Locks SPEC-001 AC5-AC7 and SPEC-002 AC6 (api sections 8-9, delta D5, D7)."""
import re

import pytest

from conftest import TS_RE, Svc


def nf(resp):
    st, b = resp
    assert st == 404
    assert set(b) == {"error"}
    assert set(b["error"]) == {"code", "message", "field"}
    assert b["error"]["code"] == "not_found" and b["error"]["field"] is None


def test_list_own_only_ascending(svc):
    a1 = svc.new("u-emp-01", description="a1")
    b1 = svc.new("u-emp-02", description="b1")
    a2 = svc.new("u-emp-01", description="a2")
    st, b = svc.req("GET", "/expenses", "u-emp-01")
    assert st == 200 and set(b) == {"items"}
    assert b["items"] == [a1, a2]
    assert svc.req("GET", "/expenses", "u-emp-02")[1]["items"] == [b1]


def test_list_empty(svc):
    svc.new("u-emp-01")
    assert svc.req("GET", "/expenses", "u-emp-03") == (200, {"items": []})


def test_list_excludes_subordinates_expenses(svc):
    svc.new("u-emp-01")
    for mgr in ("u-mgr-eng", "u-vp-ops", "u-ceo"):
        assert svc.req("GET", "/expenses", mgr) == (200, {"items": []})


def test_list_shows_final_statuses(svc):
    a = svc.new("u-emp-01")
    b = svc.new("u-emp-01")
    svc.approve("u-mgr-eng", a["id"])
    svc.reject("u-mgr-eng", b["id"], "nope")
    items = svc.req("GET", "/expenses", "u-emp-01")[1]["items"]
    assert [(e["id"], e["status"]) for e in items] == [(1, "approved"), (2, "rejected")]
    assert items[1]["rejection_reason"] == "nope"


def test_get_as_submitter(svc):
    b = svc.new("u-emp-01")
    assert svc.get("u-emp-01", b["id"]) == (200, b)


@pytest.mark.parametrize("viewer", ["u-mgr-eng", "u-vp-ops", "u-ceo"])
def test_get_and_audit_as_chain_member(svc, viewer):
    b = svc.new("u-emp-01")
    assert svc.get(viewer, b["id"]) == (200, b)
    st, a = svc.audit(viewer, b["id"])
    assert st == 200 and [e["event"] for e in a["items"]] == ["submitted"]


@pytest.mark.parametrize("viewer", ["u-emp-02", "u-emp-03", "u-mgr-fin", "u-mgr-zero", "u-emp-06", "u-emp-08"])
def test_outsider_gets_404(svc, viewer):
    b = svc.new("u-emp-01")
    nf(svc.get(viewer, b["id"]))
    nf(svc.audit(viewer, b["id"]))


def test_subordinate_cannot_see_managers_expense(svc):
    b = svc.new("u-mgr-eng")
    nf(svc.get("u-emp-01", b["id"]))
    nf(svc.audit("u-emp-01", b["id"]))
    nf(svc.get("u-mgr-zero", b["id"]))
    assert svc.get("u-vp-ops", b["id"])[0] == 200
    assert svc.get("u-ceo", b["id"])[0] == 200


def test_chain_is_per_submitter(svc):
    b = svc.new("u-emp-04")  # manager u-mgr-fin
    assert svc.get("u-mgr-fin", b["id"])[0] == 200
    assert svc.get("u-vp-ops", b["id"])[0] == 200
    nf(svc.get("u-mgr-eng", b["id"]))
    c = svc.new("u-emp-06")  # chain: mgr-zero, mgr-eng, vp-ops, ceo
    for u in ("u-mgr-zero", "u-mgr-eng", "u-vp-ops", "u-ceo"):
        assert svc.get(u, c["id"])[0] == 200
    nf(svc.get("u-mgr-fin", c["id"]))


def test_top_of_chain_expense_visible_only_to_self(svc):
    b = svc.new("u-ceo")
    assert b["current_approver_id"] is None and b["status"] == "pending"
    assert svc.get("u-ceo", b["id"]) == (200, b)
    nf(svc.get("u-vp-ops", b["id"]))
    nf(svc.get("u-emp-01", b["id"]))
    assert svc.audit("u-ceo", b["id"])[1]["items"][0]["assigned_to"] is None


@pytest.mark.parametrize("sid", ["999", "0", "01", "1.0", "abc", "-1", "%31", "1e0", "99999999999999999999"])
def test_bad_or_missing_id_404(svc, sid):
    svc.new("u-emp-01")
    nf(svc.req("GET", "/expenses/%s" % sid, "u-emp-01"))
    nf(svc.req("GET", "/expenses/%s/audit" % sid, "u-emp-01"))
    assert svc.get("u-emp-01", "1")[0] == 200


def test_audit_full_history_ordering(svc):
    e = svc.new("u-emp-01", amount="6000.00")
    svc.approve("u-mgr-eng", e["id"])
    svc.approve("u-vp-ops", e["id"])
    svc.approve("u-ceo", e["id"])
    st, a = svc.audit("u-emp-01", e["id"])
    assert st == 200
    items = a["items"]
    assert [i["seq"] for i in items] == [1, 2, 3, 4]
    assert [i["event"] for i in items] == ["submitted", "escalated", "first_approval", "approved"]
    ats = [i["at"] for i in items]
    assert all(re.match(TS_RE, t) for t in ats)
    assert ats == sorted(ats)
    assert svc.audit("u-ceo", e["id"]) == (200, a)


def test_reading_records_nothing(svc):
    e = svc.new("u-emp-01")
    for _ in range(3):
        svc.get("u-emp-01", e["id"])
        svc.audit("u-mgr-eng", e["id"])
        svc.req("GET", "/expenses", "u-emp-01")
        svc.req("GET", "/approvals", "u-mgr-eng")
        svc.get("u-emp-02", e["id"])
    assert len(svc.audit("u-emp-01", e["id"])[1]["items"]) == 1


def test_data_survives_restart(svc):
    e = svc.new("u-emp-01")
    svc.approve("u-mgr-eng", e["id"])
    svc.stop()
    svc.start()
    st, b = svc.get("u-emp-01", e["id"])
    assert st == 200 and b["status"] == "approved"
    assert [i["event"] for i in svc.audit("u-emp-01", e["id"])[1]["items"]] == ["submitted", "approved"]
    assert svc.new("u-emp-01")["id"] == 2
