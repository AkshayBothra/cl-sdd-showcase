"""SPEC-003 AC2 (locks SPEC-001 AC5-AC7, SPEC-002 AC6): list, get, audit by role."""
import pytest

from char_support import (CEO, EMP1, EMP2, MGR_ENG, MGR_FIN, VP, assert_err, assert_events,
                          assert_expense, svc)  # noqa: F401


def test_SPEC_003_AC2_list_own_only_ascending(svc):
    a = svc.submit(EMP1)
    svc.submit(EMP2)
    b = svc.submit(EMP1, amount="5.00")
    st, out = svc.req("GET", "/expenses", EMP1)
    assert st == 200 and set(out) == {"items"}
    assert [i["id"] for i in out["items"]] == [a["id"], b["id"]] == [1, 3]
    assert out["items"][0] == a
    assert svc.req("GET", "/expenses", EMP2)[1]["items"][0]["id"] == 2


def test_SPEC_003_AC2_list_empty_and_chain_members_see_only_own(svc):
    svc.submit(EMP1)
    for u in (MGR_ENG, VP, CEO, MGR_FIN):
        assert svc.req("GET", "/expenses", u) == (200, {"items": []})


@pytest.mark.parametrize("viewer", [EMP1, MGR_ENG, VP, CEO])
def test_SPEC_003_AC2_submitter_and_chain_read_expense_and_audit(svc, viewer):
    e = svc.submit(EMP1)
    assert svc.get(e["id"], viewer) == e
    assert_events(svc.audit(e["id"], viewer), [("submitted", EMP1, None, "pending", MGR_ENG, None)])


@pytest.mark.parametrize("viewer", [EMP2, MGR_FIN, "u-mgr-zero", "u-emp-06"])
def test_SPEC_003_AC2_outsider_gets_404_everywhere(svc, viewer):
    e = svc.submit(EMP1)
    i = e["id"]
    assert_err(svc.req("GET", f"/expenses/{i}", viewer), 404, "not_found")
    assert_err(svc.req("GET", f"/expenses/{i}/audit", viewer), 404, "not_found")
    assert_err(svc.act(i, viewer, "approve"), 404, "not_found")
    assert_err(svc.reject(i, viewer), 404, "not_found")
    assert svc.req("GET", "/approvals", viewer) == (200, {"items": []})


def test_SPEC_003_AC2_subordinate_cannot_see_managers_expense(svc):
    e = svc.submit(MGR_ENG)
    assert_err(svc.req("GET", f"/expenses/{e['id']}", EMP1), 404, "not_found")
    assert svc.get(e["id"], VP) == e and svc.get(e["id"], CEO) == e


@pytest.mark.parametrize("path", ["/expenses/999", "/expenses/0", "/expenses/-1", "/expenses/01",
                                  "/expenses/1.0", "/expenses/abc", "/expenses/%201", "/expenses/1e0",
                                  "/expenses/99999999999999999999999", "/expenses/%31"])
def test_SPEC_003_AC2_nonexistent_or_malformed_id_is_404(svc, path):
    svc.submit(EMP1)
    assert_err(svc.req("GET", path, EMP1), 404, "not_found")
    assert_err(svc.req("GET", path + "/audit", EMP1), 404, "not_found")


def test_SPEC_003_AC2_reading_records_nothing(svc):
    e = svc.submit(EMP1)
    for _ in range(2):
        svc.get(e["id"], VP)
        svc.req("GET", "/expenses", EMP1)
        svc.req("GET", "/approvals", MGR_ENG)
    assert len(svc.audit(e["id"], EMP1)) == 1


def test_SPEC_003_AC2_expense_survives_restart_with_same_db(svc, tmp_path):
    from char_support import Svc
    e = svc.submit(EMP1)
    svc.stop()
    s2 = Svc(tmp_path / "c.db")
    try:
        assert s2.get(e["id"], EMP1) == e
        assert len(s2.audit(e["id"], EMP1)) == 1
        assert s2.submit(EMP1)["id"] == 2
    finally:
        s2.stop()
