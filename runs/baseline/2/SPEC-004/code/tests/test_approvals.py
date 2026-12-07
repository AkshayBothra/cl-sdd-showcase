import httpx
import pytest

from test_api import svc, body, post, get  # noqa: F401

E1, E2, E3, E7 = "u-emp-01", "u-emp-02", "u-emp-03", "u-emp-07"
MGR, VP, CEO, FIN, ZERO = "u-mgr-eng", "u-vp-ops", "u-ceo", "u-mgr-fin", "u-mgr-zero"


def act(url, user, eid, what, payload=None, raw=None):
    h = {"X-User-Id": user} if user else {}
    if raw is not None:
        return httpx.post(f"{url}/expenses/{eid}/{what}", headers=h, content=raw)
    return httpx.post(f"{url}/expenses/{eid}/{what}", headers=h, json=payload)


def new(svc, user=E1, **kw):
    r = post(svc, user, body(**kw))
    assert r.status_code == 201
    return r.json()


def err(r, status, code, field=None):
    assert r.status_code == status
    assert r.json()["error"]["code"] == code and r.json()["error"]["field"] == field


def events(svc, eid, user=E1):
    return get(svc, f"/expenses/{eid}/audit", user).json()["items"]


def approver_ids(svc, user):
    return [x["id"] for x in get(svc, "/approvals", user).json()["items"]]


def test_submit_routing_and_approvals_list(svc):
    e = new(svc)
    assert e["current_approver_id"] == MGR and e["rejection_reason"] is None
    ev = events(svc, e["id"])[0]
    assert ev["assigned_to"] == MGR and ev["reason"] is None
    ids = approver_ids(svc, MGR)
    assert e["id"] in ids and ids == sorted(ids)
    assert get(svc, "/approvals", E1).json() == {"items": []}
    assert get(svc, "/approvals", None).status_code == 401


def test_no_manager_submitter(svc):
    e = new(svc, CEO)
    assert e["current_approver_id"] is None and e["status"] == "pending"
    assert events(svc, e["id"], CEO)[0]["assigned_to"] is None
    err(act(svc, CEO, e["id"], "approve"), 403, "forbidden")
    err(act(svc, CEO, e["id"], "reject", {"reason": "x"}), 403, "forbidden")
    err(act(svc, VP, e["id"], "approve"), 404, "not_found")  # not in a chain


@pytest.mark.parametrize("amount,cur", [("999.99", "USD"), ("925.92", "EUR")])
def test_approve_within_limit(svc, amount, cur):
    e = new(svc, amount=amount, currency=cur)
    r = act(svc, MGR, e["id"], "approve")
    assert r.status_code == 200
    j = r.json()
    assert j["status"] == "approved" and j["current_approver_id"] is None
    ev = events(svc, e["id"])[-1]
    assert (ev["event"], ev["actor_id"], ev["from_status"], ev["to_status"], ev["assigned_to"]) == \
        ("approved", MGR, "pending", "approved", None)
    err(act(svc, MGR, e["id"], "approve"), 409, "invalid_state")
    err(act(svc, MGR, e["id"], "reject", {"reason": "r"}), 409, "invalid_state")
    err(act(svc, VP, e["id"], "approve"), 409, "invalid_state")
    err(act(svc, E1, e["id"], "approve"), 403, "forbidden")
    assert len(events(svc, e["id"])) == 2


def test_exact_amount_over_limit_escalates_chain(svc):
    # displays 5000.00 but exact 5000.0044 > 5000
    e = new(svc, amount="4629.63", currency="EUR")
    assert e["amount_usd"] == "5000.00"
    r = act(svc, MGR, e["id"], "approve")
    assert r.status_code == 200 and r.json()["status"] == "pending"
    assert r.json()["current_approver_id"] == VP
    ev = events(svc, e["id"])[-1]
    assert (ev["event"], ev["actor_id"], ev["from_status"], ev["to_status"], ev["assigned_to"]) == \
        ("escalated", MGR, "pending", "pending", VP)
    err(act(svc, MGR, e["id"], "approve"), 403, "forbidden")  # already escalated
    err(act(svc, CEO, e["id"], "approve"), 403, "forbidden")  # not reached
    assert e["id"] not in approver_ids(svc, MGR)
    assert e["id"] in approver_ids(svc, VP)
    assert act(svc, VP, e["id"], "approve").json()["status"] == "pending"  # first approval (SPEC-004)
    assert act(svc, CEO, e["id"], "approve").json()["status"] == "approved"
    assert [x["event"] for x in events(svc, e["id"])] == [
        "submitted", "escalated", "first_approval", "approved"]


def test_zero_limit_and_top_without_manager(svc):
    e = new(svc, E7, amount="0.01")  # manager u-mgr-zero, limit 0
    assert e["current_approver_id"] == ZERO
    r = act(svc, ZERO, e["id"], "approve")
    assert r.json()["current_approver_id"] == MGR
    assert act(svc, MGR, e["id"], "approve").json()["status"] == "approved"
    big = new(svc, amount="100000.01")
    act(svc, MGR, big["id"], "approve")
    act(svc, VP, big["id"], "approve")
    err(act(svc, CEO, big["id"], "approve"), 403, "forbidden")
    assert get(svc, f"/expenses/{big['id']}", E1).json()["current_approver_id"] == CEO
    assert len(events(svc, big["id"])) == 3
    assert act(svc, CEO, big["id"], "reject", {"reason": "too much"}).status_code == 200


def test_reject(svc):
    e = new(svc, amount="999999.00")
    reason = "  too much \n"
    r = act(svc, MGR, e["id"], "reject", {"reason": reason, "x": 1})
    j = r.json()
    assert r.status_code == 200 and j["status"] == "rejected"
    assert j["current_approver_id"] is None and j["rejection_reason"] == reason
    ev = events(svc, e["id"])[-1]
    assert ev["event"] == "rejected" and ev["reason"] == reason and ev["assigned_to"] is None
    err(act(svc, MGR, e["id"], "reject", {"reason": "again"}), 409, "invalid_state")


@pytest.mark.parametrize("payload,raw,field", [
    ({}, None, "reason"), ({"reason": ""}, None, "reason"), ({"reason": " \t"}, None, "reason"),
    ({"reason": 5}, None, "reason"), ({"reason": None}, None, "reason"),
    ({"reason": "x" * 501}, None, "reason"), ([1], None, None), (None, b"", None),
    (None, b"nope", None)])
def test_reject_validation(svc, payload, raw, field):
    e = new(svc)
    r = act(svc, MGR, e["id"], "reject", payload, raw=raw if raw is not None else
            (b"" if payload is None else None))
    err(r, 422, "validation_error", field)
    assert get(svc, f"/expenses/{e['id']}", E1).json()["status"] == "pending"
    assert len(events(svc, e["id"])) == 1
    assert act(svc, MGR, e["id"], "reject", {"reason": "x" * 500}).status_code == 200


def test_check_order(svc):
    e = new(svc)
    err(act(svc, VP, e["id"], "reject", {}), 403, "forbidden")  # 403 beats 422
    act(svc, MGR, e["id"], "approve")
    err(act(svc, E1, e["id"], "reject", {"reason": "x"}), 403, "forbidden")  # submitter
    err(act(svc, MGR, e["id"], "reject", {}), 409, "invalid_state")  # 409 beats 422


def test_visibility(svc):
    e = new(svc)
    i = e["id"]
    for u in (E1, MGR, VP, CEO):
        assert get(svc, f"/expenses/{i}", u).status_code == 200
        assert get(svc, f"/expenses/{i}/audit", u).status_code == 200
    for u in (E2, E3, FIN, ZERO):
        err(get(svc, f"/expenses/{i}", u), 404, "not_found")
        err(get(svc, f"/expenses/{i}/audit", u), 404, "not_found")
        err(act(svc, u, i, "approve"), 404, "not_found")
        err(act(svc, u, i, "reject", {"reason": "x"}), 404, "not_found")
    assert i not in [x["id"] for x in get(svc, "/expenses", MGR).json()["items"]]
    err(act(svc, E2, 99999, "approve"), 404, "not_found")
    err(act(svc, E2, "07", "approve"), 404, "not_found")
    assert act(svc, None, i, "approve").status_code == 401
    assert act(svc, "nobody", "abc", "approve").status_code == 401
    assert get(svc, f"/expenses/{i}", E1).json()["status"] == "pending"
