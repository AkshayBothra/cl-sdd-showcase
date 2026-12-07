"""Adversarial black-box tests for SPEC-002. Ids SPEC-002-AC1..AC7 in test names.
Org discovered at runtime: emp-01/emp-02 -> u-mgr-eng -> u-vp-ops -> u-ceo (top)."""
import os, json, urllib.request, urllib.error
from decimal import Decimal
import pytest

B = os.environ.get("CL_SDD_BASE_URL")
if not B:
    pytest.skip("CL_SDD_BASE_URL unset", allow_module_level=True)

SUB, PEER, M, V, C = "u-emp-01", "u-emp-02", "u-mgr-eng", "u-vp-ops", "u-ceo"


def call(m, p, u=None, body=None, raw=None):
    h = {}
    if u is not None:
        h["X-User-Id"] = u
    d = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    r = urllib.request.Request(B + p, data=d, method=m, headers=h)
    try:
        x = urllib.request.urlopen(r, timeout=10)
        return x.status, json.loads(x.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def sub(amount="1.00", cur="USD", u=SUB):
    s, e = call("POST", "/expenses", u, {"amount": amount, "currency": cur, "category": "other", "description": "adv"})
    assert s == 201, e
    return e


def snap(i, u=SUB):
    return call("GET", f"/expenses/{i}", u), call("GET", f"/expenses/{i}/audit", u)


def money(c):
    return f"{c // 100}.{c % 100:02d}"


def limit_of(approver, prefix):
    """Find approver's limit in cents by bisection: submit X, push to approver, approve."""
    def within(cents):
        e = sub(money(cents))
        cur = e["current_approver_id"]
        while cur != approver:
            s, r = call("POST", f"/expenses/{e['id']}/approve", cur)
            if s != 200 or r["status"] != "pending":
                return None
            cur = r["current_approver_id"]
        s, r = call("POST", f"/expenses/{e['id']}/approve", approver)
        return s == 200 and r["status"] == "approved"
    lo, hi = 0, 99999999999
    if within(hi):
        return None
    while hi - lo > 1:
        mid = (lo + hi) // 2
        w = within(mid)
        if w is None:
            hi = mid
        elif w:
            lo = mid
        else:
            hi = mid
    return lo


@pytest.fixture(scope="module")
def mgr_limit():
    # use amounts only reachable by mgr directly: mgr is first approver so no prefix needed
    return limit_of(M, None)


def test_SPEC_002_AC1_routing_and_approvals_list():
    e = sub()
    assert e["current_approver_id"] == M and e["rejection_reason"] is None
    s, a = call("GET", "/audit-none")  # unauth junk path should not crash
    s, au = call("GET", f"/expenses/{e['id']}/audit", SUB)
    ev = au["items"][0]
    assert ev["assigned_to"] == M and ev["reason"] is None
    s, ap = call("GET", "/approvals", M)
    assert s == 200
    ids = [x["id"] for x in ap["items"]]
    assert e["id"] in ids and ids == sorted(ids)
    assert all(x["status"] == "pending" and x["current_approver_id"] == M for x in ap["items"])
    assert call("GET", "/approvals", SUB)[1]["items"] == [] or all(x["current_approver_id"] == SUB for x in call("GET", "/approvals", SUB)[1]["items"])
    assert call("GET", "/approvals")[0] == 401
    assert call("GET", "/approvals", "nobody")[0] == 401


def test_SPEC_002_AC1_top_user_no_manager_submission():
    e = sub(u=C)
    assert e["current_approver_id"] is None and e["status"] == "pending"
    ev = call("GET", f"/expenses/{e['id']}/audit", C)[1]["items"][0]
    assert ev["assigned_to"] is None
    for act in ("approve", "reject"):
        s, r = call("POST", f"/expenses/{e['id']}/{act}", C, {"reason": "x"})
        assert s == 403 and r["error"]["code"] == "forbidden"  # submitter
    # chain-less expense: nobody else can see it -> 404
    assert call("POST", f"/expenses/{e['id']}/approve", M)[0] == 404


def test_SPEC_002_AC2_approve_within_limit_and_events():
    e = sub("1.00")
    s, r = call("POST", f"/expenses/{e['id']}/approve", M, raw=b"garbage not json")
    assert s == 200 and r["status"] == "approved" and r["current_approver_id"] is None
    ev = call("GET", f"/expenses/{e['id']}/audit", SUB)[1]["items"]
    assert len(ev) == 2
    x = ev[1]
    assert (x["event"], x["actor_id"], x["from_status"], x["to_status"], x["assigned_to"], x["reason"]) == \
        ("approved", M, "pending", "approved", None, None)
    assert call("GET", "/approvals", M)[1]["items"] == [] or e["id"] not in [i["id"] for i in call("GET", "/approvals", M)[1]["items"]]


def test_SPEC_002_AC2_AC3_boundary_exact(mgr_limit):
    if mgr_limit is None:
        pytest.skip("limit unbounded")
    # exactly at limit approved; one cent above escalates (USD)
    at = sub(money(mgr_limit))
    s, r = call("POST", f"/expenses/{at['id']}/approve", M)
    assert s == 200 and r["status"] == "approved"
    above = sub(money(mgr_limit + 1))
    s, r = call("POST", f"/expenses/{above['id']}/approve", M)
    assert s == 200 and r["status"] == "pending" and r["current_approver_id"] == V
    ev = call("GET", f"/expenses/{above['id']}/audit", SUB)[1]["items"][-1]
    assert ev["event"] == "escalated" and ev["actor_id"] == M and ev["assigned_to"] == V
    assert ev["from_status"] == ev["to_status"] == "pending"


def test_SPEC_002_AC3_eur_rounding_boundary(mgr_limit):
    """Find EUR amount whose exact USD (x1.08) is just above/below the limit."""
    if mgr_limit is None:
        pytest.skip("limit unbounded")
    lim = Decimal(mgr_limit) / 100
    # EUR cents n: exact = n*1.08/100. choose largest n with n*0.0108 <= lim
    n = int(lim / Decimal("0.0108"))
    while Decimal(n) * Decimal("0.0108") > lim:
        n -= 1
    while Decimal(n + 1) * Decimal("0.0108") <= lim:
        n += 1
    below = sub(money(n), "EUR")
    above = sub(money(n + 1), "EUR")
    s, r = call("POST", f"/expenses/{below['id']}/approve", M)
    assert r["status"] == "approved", (n, r)
    s, r = call("POST", f"/expenses/{above['id']}/approve", M)
    assert r["status"] == "pending" and r["current_approver_id"] == V, (n + 1, r)


def test_SPEC_002_AC3_no_manager_over_limit_forbidden_no_change():
    e = sub("999999999.99")
    call("POST", f"/expenses/{e['id']}/approve", M)
    call("POST", f"/expenses/{e['id']}/approve", V)
    before = snap(e["id"])
    s, r = call("POST", f"/expenses/{e['id']}/approve", C)
    assert s == 403 and r["error"]["code"] == "forbidden" and r["error"]["field"] is None
    assert snap(e["id"]) == before
    # reject still allowed regardless of limit
    s, r = call("POST", f"/expenses/{e['id']}/reject", C, {"reason": "too big"})
    assert s == 200 and r["status"] == "rejected"


def test_SPEC_002_AC4_reject_valid_and_exact_reason():
    e = sub()
    reason = "  padded é \n reason  "
    s, r = call("POST", f"/expenses/{e['id']}/reject", M, {"reason": reason, "extra": 1})
    assert s == 200 and r["status"] == "rejected" and r["current_approver_id"] is None
    assert r["rejection_reason"] == reason
    ev = call("GET", f"/expenses/{e['id']}/audit", SUB)[1]["items"][-1]
    assert ev["event"] == "rejected" and ev["reason"] == reason and ev["assigned_to"] is None
    assert ev["from_status"] == "pending" and ev["to_status"] == "rejected" and ev["actor_id"] == M


def test_SPEC_002_AC4_reason_500_ok_501_bad():
    e = sub()
    assert call("POST", f"/expenses/{e['id']}/reject", M, {"reason": "x" * 501})[0] == 422
    e2 = sub()
    assert call("POST", f"/expenses/{e2['id']}/reject", M, {"reason": "é" * 500})[0] == 200


@pytest.mark.parametrize("body,field", [
    ({}, "reason"), ({"reason": ""}, "reason"), ({"reason": "   "}, "reason"), ({"reason": "\t\n  "}, "reason"),
    ({"reason": None}, "reason"), ({"reason": 5}, "reason"), ({"reason": ["a"]}, "reason"),
    ({"reason": True}, "reason"), ({"reason": "x" * 501}, "reason"),
])
def test_SPEC_002_AC4_invalid_reason(body, field):
    e = sub()
    before = snap(e["id"])
    s, r = call("POST", f"/expenses/{e['id']}/reject", M, body)
    assert s == 422 and r["error"]["code"] == "validation_error" and r["error"]["field"] == field
    assert snap(e["id"]) == before


@pytest.mark.parametrize("raw", [b"", b"not json", b"[]", b'"s"', b"null", b"5", b"{", b"\xff\xfe"])
def test_SPEC_002_AC4_non_object_body(raw):
    e = sub()
    before = snap(e["id"])
    s, r = call("POST", f"/expenses/{e['id']}/reject", M, raw=raw)
    assert s == 422 and r["error"]["code"] == "validation_error" and r["error"]["field"] is None, (s, r)
    assert snap(e["id"]) == before


def test_SPEC_002_AC5_forbidden_cases_no_change():
    e = sub("999999999.99")
    call("POST", f"/expenses/{e['id']}/approve", M)  # now at V
    for who in (SUB, M, C):
        for act, body in (("approve", None), ("reject", {"reason": "r"})):
            before = snap(e["id"])
            s, r = call("POST", f"/expenses/{e['id']}/{act}", who, body)
            assert s == 403 and r["error"]["code"] == "forbidden" and r["error"]["field"] is None, (who, act, s, r)
            assert snap(e["id"]) == before


def test_SPEC_002_AC5_submitter_forbidden_even_with_bad_reason_and_final():
    e = sub()
    s, r = call("POST", f"/expenses/{e['id']}/reject", SUB, {"reason": ""})
    assert s == 403  # 403 precedes 422
    call("POST", f"/expenses/{e['id']}/approve", M)
    for act in ("approve", "reject"):
        assert call("POST", f"/expenses/{e['id']}/{act}", SUB, {"reason": "x"})[0] == 403  # 403 precedes 409


def test_SPEC_002_AC5_check_order_not_current_before_422():
    e = sub("999999999.99")
    s, r = call("POST", f"/expenses/{e['id']}/reject", V, {"reason": ""})
    assert s == 403  # not current approver precedes validation


def test_SPEC_002_AC6_visibility():
    e = sub()
    i = e["id"]
    for who in (SUB, M, V, C):
        assert call("GET", f"/expenses/{i}", who)[0] == 200
        assert call("GET", f"/expenses/{i}/audit", who)[0] == 200
    before = snap(i)
    for p, body in ((f"/expenses/{i}", None), (f"/expenses/{i}/audit", None)):
        s, r = call("GET", p, PEER)
        assert s == 404 and r["error"]["code"] == "not_found"
    for act in ("approve", "reject"):
        s, r = call("POST", f"/expenses/{i}/{act}", PEER, {"reason": "x"})
        assert s == 404 and r["error"]["code"] == "not_found"
    assert snap(i) == before
    # manager's own expense: SUB (subordinate) can't see it
    own = sub(u=M)
    assert call("GET", f"/expenses/{own['id']}", SUB)[0] == 404
    assert call("POST", f"/expenses/{own['id']}/approve", SUB)[0] == 404
    # GET /expenses only own
    ids = [x["id"] for x in call("GET", "/expenses", M)[1]["items"]]
    assert i not in ids and own["id"] in ids
    # nonexistent / odd ids
    for bad in ("99999999", "07", "1.0", "abc", "-1"):
        assert call("GET", f"/expenses/{bad}", SUB)[0] == 404
        assert call("POST", f"/expenses/{bad}/approve", M)[0] == 404


def test_SPEC_002_AC6_404_precedes_403_and_401_precedes_all():
    e = sub()
    assert call("POST", f"/expenses/{e['id']}/approve")[0] == 401
    assert call("POST", f"/expenses/{e['id']}/approve", "")[0] == 401
    assert call("POST", f"/expenses/{e['id']}/approve", M.upper())[0] == 401
    assert call("POST", "/expenses/9999999/approve")[0] == 401


def test_SPEC_002_AC7_final_states_409_no_change():
    a = sub()
    call("POST", f"/expenses/{a['id']}/approve", M)
    r_ = sub()
    call("POST", f"/expenses/{r_['id']}/reject", M, {"reason": "no"})
    for e in (a, r_):
        for who in (M, V, C):
            for act in ("approve", "reject"):
                before = snap(e["id"])
                s, r = call("POST", f"/expenses/{e['id']}/{act}", who, {"reason": ""})
                assert s == 409 and r["error"]["code"] == "invalid_state" and r["error"]["field"] is None, (who, act, s, r)
                assert snap(e["id"]) == before


def test_SPEC_002_AC7_rejected_stays_rejected_in_list():
    e = sub()
    call("POST", f"/expenses/{e['id']}/reject", M, {"reason": "no"})
    assert e["id"] not in [x["id"] for x in call("GET", "/approvals", M)[1]["items"]]
    g = call("GET", f"/expenses/{e['id']}", SUB)[1]
    assert g["status"] == "rejected" and g["rejection_reason"] == "no"


def test_SPEC_002_AC3_limit_zero_user_or_chain_walk_seq_gapless():
    e = sub("999999999.99")
    call("POST", f"/expenses/{e['id']}/approve", M)
    call("POST", f"/expenses/{e['id']}/approve", V)
    ev = call("GET", f"/expenses/{e['id']}/audit", SUB)[1]["items"]
    assert [x["seq"] for x in ev] == [1, 2, 3]
    assert [x["assigned_to"] for x in ev] == [M, V, C]
    assert call("GET", "/approvals", C)[1]["items"] and e["id"] in [x["id"] for x in call("GET", "/approvals", C)[1]["items"]]
