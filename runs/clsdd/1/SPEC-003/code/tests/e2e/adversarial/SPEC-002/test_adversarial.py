"""Adversarial black-box tests for SPEC-002. Org shape is discovered from the running app:
u-emp-01 -> u-mgr-eng -> u-vp-ops -> u-ceo (u-ceo has no manager). u-emp-02 is a peer."""
import os
import sys
from decimal import Decimal

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from helpers import call, submit  # noqa: E402

SUB, M1, M2, TOP, PEER = "u-emp-01", "u-mgr-eng", "u-vp-ops", "u-ceo", "u-emp-02"
BIG = ("999999999.99", "GBP")


def snap(i, uid=SUB):
    return call("GET", f"/expenses/{i}", uid), call("GET", f"/expenses/{i}/audit", uid)


def approve(i, uid):
    return call("POST", f"/expenses/{i}/approve", uid)


def reject(i, uid, body):
    return call("POST", f"/expenses/{i}/reject", uid, body)


def limit_of(uid_level):
    """Find approver limit (in cents) by binary search with USD expenses submitted by SUB.
    Only valid for M1 (the first approver)."""
    lo, hi = 0, 99999999999  # cents
    # find largest cents c such that approve on c cents approves outright
    if not _within(0):
        return None
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if _within(mid):
            lo = mid
        else:
            hi = mid - 1
    return lo


def _within(cents):
    if cents == 0:
        cents_ = 1
    else:
        cents_ = cents
    amt = f"{cents_ // 100}.{cents_ % 100:02d}"
    e = submit(SUB, amt)
    s, r = approve(e["id"], M1)
    assert s == 200, (s, r)
    return r["status"] == "approved"


@pytest.fixture(scope="module")
def m1_limit():
    # smallest positive amount; if even 0.01 escalates, limit is 0
    c = limit_of(M1)
    return c if c is not None else 0


def fmt(cents):
    return f"{cents // 100}.{cents % 100:02d}"


def test_ac1_routing_and_approvals_list():
    """SPEC-002-AC1"""
    e = submit(SUB)
    assert e["current_approver_id"] == M1 and e["rejection_reason"] is None
    s, a = call("GET", f"/expenses/{e['id']}/audit", SUB)
    assert a["items"][0]["assigned_to"] == M1 and a["items"][0]["reason"] is None
    s, l = call("GET", "/approvals", M1)
    assert s == 200
    ids = [x["id"] for x in l["items"]]
    assert e["id"] in ids and ids == sorted(ids)
    assert all(x["status"] == "pending" and x["current_approver_id"] == M1 for x in l["items"])
    # others do not see it
    assert e["id"] not in [x["id"] for x in call("GET", "/approvals", M2)[1]["items"]]
    assert call("GET", "/approvals", SUB)[1]["items"] is not None


def test_ac1_no_manager_submitter():
    """SPEC-002-AC1 top user submits: no approver"""
    e = submit(TOP)
    assert e["current_approver_id"] is None
    s, a = call("GET", f"/expenses/{e['id']}/audit", TOP)
    assert a["items"][0]["assigned_to"] is None
    assert e["id"] not in [x["id"] for x in call("GET", "/approvals", TOP)[1]["items"]]
    # AC5: nobody can act, even TOP (submitter) -> 403
    assert approve(e["id"], TOP)[0] == 403
    assert reject(e["id"], TOP, {"reason": "r"})[0] == 403
    # subordinate not in chain -> 404
    assert approve(e["id"], M2)[0] == 404


def test_ac1_approvals_requires_auth():
    """SPEC-002-AC1 identity"""
    assert call("GET", "/approvals")[0] == 401
    assert call("GET", "/approvals", "nobody")[0] == 401


def test_ac2_ac3_boundary(m1_limit):
    """SPEC-002-AC2 SPEC-002-AC3 exact-limit boundary on first approver"""
    lim = m1_limit
    if lim == 0:
        pytest.skip("limit 0")
    e = submit(SUB, fmt(lim))
    s, r = approve(e["id"], M1)
    assert (s, r["status"], r["current_approver_id"]) == (200, "approved", None)
    ev = call("GET", f"/expenses/{e['id']}/audit", SUB)[1]["items"][-1]
    assert (ev["event"], ev["actor_id"], ev["from_status"], ev["to_status"], ev["assigned_to"]) == \
        ("approved", M1, "pending", "approved", None)
    e = submit(SUB, fmt(lim + 1))
    s, r = approve(e["id"], M1)
    assert (s, r["status"], r["current_approver_id"]) == (200, "pending", M2)
    ev = call("GET", f"/expenses/{e['id']}/audit", SUB)[1]["items"][-1]
    assert (ev["event"], ev["actor_id"], ev["assigned_to"]) == ("escalated", M1, M2)


def test_ac3_fx_rounding_trick(m1_limit):
    """SPEC-002-AC3 exact vs displayed amount: EUR rate 1.08 (per contract); find an
    EUR amount whose exact USD is just above limit but display equals limit."""
    lim = Decimal(m1_limit) / 100
    # amount EUR a s.t. a*1.08 slightly > lim but rounds to lim : try candidates near lim/1.08
    base = int((lim / Decimal("1.08")) * 100)
    found = 0
    for c in range(max(base - 3, 1), base + 4):
        a = Decimal(c) / 100
        exact = a * Decimal("1.0800")
        disp = exact.quantize(Decimal("0.01"), rounding="ROUND_HALF_UP")
        if exact > lim and disp == lim:
            e = submit(SUB, fmt(c), "EUR")
            assert e["amount_usd"] == f"{lim:.2f}"
            s, r = approve(e["id"], M1)
            assert r["status"] == "pending" and r["current_approver_id"] == M2, (c, r)
            found += 1
        elif exact <= lim:
            e = submit(SUB, fmt(c), "EUR")
            s, r = approve(e["id"], M1)
            assert r["status"] == "approved", (c, exact, lim, r)
    if not found:
        pytest.skip("no trick amount for this limit")


def test_ac2_ac3_ac5_climb_and_top_forbidden():
    """SPEC-002-AC3 climb chain, top has no manager and not within limit -> 403 no change"""
    e = submit(SUB, *BIG)
    i = e["id"]
    assert approve(i, M1)[1]["current_approver_id"] == M2
    # M1 again -> 403 (AC5)
    before = snap(i)
    assert approve(i, M1)[0] == 403
    assert reject(i, M1, {"reason": "r"})[0] == 403
    assert approve(i, TOP)[0] == 403  # higher manager not yet reached
    assert reject(i, TOP, {"reason": "r"})[0] == 403
    assert snap(i) == before
    assert approve(i, M2)[1]["current_approver_id"] == TOP
    before = snap(i)
    s, r = approve(i, TOP)
    assert s == 403 and r["error"]["code"] == "forbidden" and r["error"]["field"] is None
    assert snap(i) == before
    # TOP may still reject regardless of limit
    s, r = reject(i, TOP, {"reason": "too much"})
    assert s == 200 and r["status"] == "rejected" and r["rejection_reason"] == "too much"
    assert r["current_approver_id"] is None


def test_ac4_reject_validation_and_exact_reason():
    """SPEC-002-AC4"""
    e = submit(SUB)
    i = e["id"]
    before = snap(i)
    bad_field = [{}, {"reason": ""}, {"reason": "   "}, {"reason": None}, {"reason": "a" * 501},
                 {"reason": 5}, {"reason": ["x"]}, {"reason": True}, {"reason": "　\t\n"}]
    for b in bad_field:
        s, r = reject(i, M1, b)
        assert s == 422 and r["error"]["code"] == "validation_error" and r["error"]["field"] == "reason", b
    for b in [b"", b"not json", [], "str", 5, None]:
        body = b if isinstance(b, bytes) else __import__("json").dumps(b).encode()
        s, r = reject(i, M1, body)
        assert s == 422 and r["error"]["field"] is None, (b, s, r)
    assert snap(i) == before
    reason = "  " + "é" * 498 + "  "  # 502 chars -> invalid
    assert reject(i, M1, {"reason": reason})[0] == 422
    reason = " " + "é" * 498 + " "  # exactly 500, with surrounding spaces
    s, r = reject(i, M1, {"reason": reason, "extra": 1})
    assert s == 200 and r["rejection_reason"] == reason and r["status"] == "rejected"
    ev = call("GET", f"/expenses/{i}/audit", SUB)[1]["items"][-1]
    assert ev["event"] == "rejected" and ev["reason"] == reason and ev["assigned_to"] is None
    assert ev["actor_id"] == M1 and ev["from_status"] == "pending" and ev["to_status"] == "rejected"
    assert call("GET", f"/expenses/{i}", SUB)[1]["rejection_reason"] == reason


def test_ac4_one_char_reason_and_astral():
    """SPEC-002-AC4 boundary lengths by code point"""
    e = submit(SUB)
    assert reject(e["id"], M1, {"reason": "\U0001F600" * 501})[0] == 422
    s, r = reject(e["id"], M1, {"reason": "\U0001F600" * 500})
    assert s == 200
    e = submit(SUB)
    s, r = reject(e["id"], M1, {"reason": "x"})
    assert s == 200 and r["rejection_reason"] == "x"


def test_ac5_submitter_any_status():
    """SPEC-002-AC5 submitter self-approve/reject => 403, in pending, approved, rejected"""
    p = submit(SUB)["id"]
    a = submit(SUB)["id"]
    approve(a, M1)
    r_ = submit(SUB)["id"]
    reject(r_, M1, {"reason": "no"})
    for i in (p, a, r_):
        before = snap(i)
        for s, r in (approve(i, SUB), reject(i, SUB, {"reason": "x"}), reject(i, SUB, {})):
            assert s == 403 and r["error"]["code"] == "forbidden" and r["error"]["field"] is None
        assert snap(i) == before


def test_ac5_forbidden_precedes_validation():
    """SPEC-002-AC5 non-current approver with bad reason gets 403 not 422"""
    i = submit(SUB, *BIG)["id"]
    assert reject(i, M2, {})[0] == 403
    assert reject(i, M2, b"junk")[0] == 403
    assert reject(i, SUB, b"junk")[0] == 403


def test_ac6_visibility():
    """SPEC-002-AC6"""
    i = submit(SUB)["id"]
    for uid in (SUB, M1, M2, TOP):
        assert call("GET", f"/expenses/{i}", uid)[0] == 200
        assert call("GET", f"/expenses/{i}/audit", uid)[0] == 200
    before = snap(i)
    for uid in (PEER,):
        for r in (call("GET", f"/expenses/{i}", uid), call("GET", f"/expenses/{i}/audit", uid),
                  approve(i, uid), reject(i, uid, {"reason": "x"})):
            assert r[0] == 404 and r[1]["error"]["code"] == "not_found" and r[1]["error"]["field"] is None
    assert snap(i) == before
    # subordinate of submitter is not in chain: M1's own expense not visible to SUB
    j = submit(M1)["id"]
    for r in (call("GET", f"/expenses/{j}", SUB), approve(j, SUB), reject(j, SUB, {"reason": "x"})):
        assert r[0] == 404
    assert call("GET", f"/expenses/{j}", M2)[0] == 200
    # GET /expenses own only
    ids = [x["id"] for x in call("GET", "/expenses", M1)[1]["items"]]
    assert j in ids and i not in ids
    # 404 vs identity ordering; nonexistent / malformed ids
    assert call("GET", "/expenses/999999", SUB)[0] == 404
    for bad in ("07", "7.0", "abc", "-1", "1e0"):
        assert call("GET", f"/expenses/{bad}", SUB)[0] == 404
        assert approve(bad, SUB)[0] == 404
    assert call("GET", f"/expenses/{i}")[0] == 401
    assert call("POST", f"/expenses/{i}/approve")[0] == 401
    assert call("POST", "/expenses/999999/approve", "nobody")[0] == 401


def test_ac7_final_states():
    """SPEC-002-AC7"""
    a = submit(SUB)["id"]
    approve(a, M1)
    r_ = submit(SUB)["id"]
    reject(r_, M1, {"reason": "no"})
    for i in (a, r_):
        before = snap(i)
        for uid in (M1, M2, TOP):
            for s, r in (approve(i, uid), reject(i, uid, {"reason": "again"}), reject(i, uid, {})):
                assert s == 409 and r["error"]["code"] == "invalid_state" and r["error"]["field"] is None, (uid, s, r)
        assert snap(i) == before
        assert approve(i, PEER)[0] == 404
        assert approve(i, SUB)[0] == 403


def test_ac7_top_unreachable_final_vs_forbidden_order():
    """SPEC-002-AC7 409 precedes 403-not-current-approver and 422"""
    i = submit(SUB)["id"]
    approve(i, M1)
    assert reject(i, TOP, b"junk")[0] == 409
