"""Locks SPEC-001 AC5-AC7 and SPEC-002 AC6 (api.md sections 8-9, SPEC-002 delta D5, D7)."""
import pytest

from charlib import assert_error, assert_events, assert_expense


def test_list_empty(c):
    assert c.call("GET", "/expenses", "u-emp-01") == (200, {"items": []})
    assert c.call("GET", "/approvals", "u-emp-01") == (200, {"items": []})


def test_list_only_own_in_ascending_id_order(c):
    a = c.submit("u-emp-01", description="one")
    b = c.submit("u-emp-02", description="other user")
    d = c.submit("u-emp-01", description="two")
    e = c.submit("u-emp-01", description="three")
    st, body = c.call("GET", "/expenses", "u-emp-01")
    assert st == 200 and set(body) == {"items"}
    assert [x["id"] for x in body["items"]] == [a["id"], d["id"], e["id"]]
    assert [x["description"] for x in body["items"]] == ["one", "two", "three"]
    assert all(x["submitter_id"] == "u-emp-01" for x in body["items"])
    assert body["items"][0] == a
    assert [x["id"] for x in c.call("GET", "/expenses", "u-emp-02")[1]["items"]] == [b["id"]]


def test_list_excludes_expenses_of_reports_even_for_manager(c):
    c.submit("u-emp-01")
    assert c.call("GET", "/expenses", "u-mgr-eng") == (200, {"items": []})
    assert c.call("GET", "/expenses", "u-ceo") == (200, {"items": []})


def test_ids_are_strictly_increasing(c):
    ids = [c.submit(u)["id"] for u in ("u-emp-01", "u-emp-02", "u-emp-01", "u-emp-05")]
    assert ids == [1, 2, 3, 4]


def test_submitter_reads_expense_and_history(c):
    e = c.submit()
    st, got = c.call("GET", "/expenses/%d" % e["id"], "u-emp-01")
    assert st == 200
    assert got == e
    assert_expense(got, status="pending", current_approver_id="u-mgr-eng", rejection_reason=None)
    assert_events(c.history(e["id"], "u-emp-01"),
                  [("submitted", "u-emp-01", None, "pending", "u-mgr-eng", None)])
    st, body = c.call("GET", "/expenses/%d/audit" % e["id"], "u-emp-01")
    assert set(body) == {"items"}


@pytest.mark.parametrize("viewer", ["u-mgr-eng", "u-vp-ops", "u-ceo"])
def test_management_chain_member_sees_expense_and_history(c, viewer):
    e = c.submit("u-emp-01")
    assert c.call("GET", "/expenses/%d" % e["id"], viewer) == (200, e)
    assert_events(c.history(e["id"], viewer),
                  [("submitted", "u-emp-01", None, "pending", "u-mgr-eng", None)])


def test_deep_chain_member_sees_expense(c):
    e = c.submit("u-emp-06")  # u-mgr-zero -> u-mgr-eng -> u-vp-ops -> u-ceo
    for viewer in ("u-mgr-zero", "u-mgr-eng", "u-vp-ops", "u-ceo"):
        assert c.call("GET", "/expenses/%d" % e["id"], viewer) == (200, e)


@pytest.mark.parametrize("viewer", [
    "u-emp-02",      # peer under the same manager
    "u-mgr-fin",     # manager in another branch
    "u-emp-04",      # another branch
    "u-mgr-zero",    # sibling subtree, not in chain
])
def test_outsider_gets_404_everywhere(c, viewer):
    e = c.submit("u-emp-01")
    for path in ("/expenses/%d" % e["id"], "/expenses/%d/audit" % e["id"]):
        assert_error(c.call("GET", path, viewer), 404, "not_found")


def test_outsider_404_same_as_nonexistent(c):
    e = c.submit("u-emp-01")
    st1, b1 = c.call("GET", "/expenses/%d" % e["id"], "u-emp-04")
    st2, b2 = c.call("GET", "/expenses/999", "u-emp-04")
    assert (st1, b1["error"]["code"], b1["error"]["field"]) == (st2, b2["error"]["code"], b2["error"]["field"])


def test_subordinate_cannot_see_managers_expense(c):
    e = c.submit("u-mgr-eng")
    assert_error(c.call("GET", "/expenses/%d" % e["id"], "u-emp-01"), 404, "not_found")
    assert c.call("GET", "/expenses/%d" % e["id"], "u-vp-ops")[0] == 200


@pytest.mark.parametrize("sid", ["999", "0", "-1", "abc", "01", "1.0", "1e0", "+1", " 1", "", "99999999999999999999"])
def test_bad_or_unknown_ids_are_404(c, sid):
    c.submit()
    assert_error(c.call("GET", "/expenses/" + sid.replace(" ", "%20"), "u-emp-01"), 404, "not_found")


@pytest.mark.parametrize("sid", ["999", "07", "abc", "1.0"])
def test_bad_or_unknown_ids_audit_404(c, sid):
    c.submit()
    if sid == "07":
        c.submit()  # ids 1,2 only; "07" is not the decimal form of any id
    assert_error(c.call("GET", "/expenses/%s/audit" % sid, "u-emp-01"), 404, "not_found")


def test_leading_zero_id_is_404_even_when_id_exists(c):
    for _ in range(7):
        c.submit()
    assert c.call("GET", "/expenses/7", "u-emp-01")[0] == 200
    assert_error(c.call("GET", "/expenses/07", "u-emp-01"), 404, "not_found")


def test_approvals_lists_current_pending_in_id_order(c):
    a = c.submit("u-emp-01")
    c.submit("u-emp-04")           # goes to u-mgr-fin
    b = c.submit("u-emp-02")
    st, body = c.call("GET", "/approvals", "u-mgr-eng")
    assert st == 200 and set(body) == {"items"}
    assert [x["id"] for x in body["items"]] == [a["id"], b["id"]]
    assert body["items"][0] == a
    assert [x["id"] for x in c.call("GET", "/approvals", "u-mgr-fin")[1]["items"]] == [2]
    assert c.call("GET", "/approvals", "u-vp-ops") == (200, {"items": []})


def test_approvals_follow_the_current_approver(c):
    e = c.submit("u-emp-01", amount="6000.00", currency="USD")
    assert len(c.call("GET", "/approvals", "u-mgr-eng")[1]["items"]) == 1
    assert c.approve(e["id"], "u-mgr-eng")[0] == 200
    assert c.call("GET", "/approvals", "u-mgr-eng") == (200, {"items": []})
    assert [x["id"] for x in c.call("GET", "/approvals", "u-vp-ops")[1]["items"]] == [e["id"]]
    assert c.approve(e["id"], "u-vp-ops")[0] == 200
    assert c.call("GET", "/approvals", "u-vp-ops") == (200, {"items": []})


def test_approvals_excludes_final_and_no_approver(c):
    a = c.submit("u-emp-01")
    b = c.submit("u-emp-01")
    c.submit("u-ceo")
    c.approve(a["id"], "u-mgr-eng")
    c.reject(b["id"], "u-mgr-eng")
    assert c.call("GET", "/approvals", "u-mgr-eng") == (200, {"items": []})
    assert c.call("GET", "/approvals", "u-ceo") == (200, {"items": []})


def test_reading_records_nothing(c):
    e = c.submit()
    before = c.history(e["id"], "u-emp-01")
    for _ in range(2):
        c.call("GET", "/expenses", "u-emp-01")
        c.call("GET", "/expenses/%d" % e["id"], "u-mgr-eng")
        c.call("GET", "/expenses/%d/audit" % e["id"], "u-emp-04")
        c.call("GET", "/approvals", "u-mgr-eng")
    assert c.history(e["id"], "u-emp-01") == before
