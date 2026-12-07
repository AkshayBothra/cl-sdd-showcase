"""SPEC-003-AC2: characterize reading (list, get, audit) by submitter, chain, outsider."""
import pytest

from spec003_helpers import CEO, MGR, VP, SUBMITTER, approve, err, events, strip_at, submit

CHAIN = [MGR, VP, CEO]
OUTSIDERS = ["u-emp-02", "u-mgr-fin", "u-mgr-zero", "u-emp-06"]


def test_spec003_ac2_list_own_ascending_and_excludes_others(fresh):
    """SPEC-003-AC2"""
    a = submit(fresh, amount="1.00")
    other = submit(fresh, user="u-emp-02")
    b = submit(fresh, amount="2.00")
    c = submit(fresh, amount="3.00")
    r = fresh.req("GET", "/expenses", SUBMITTER)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/json")
    assert r.json() == {"items": [a, b, c]}
    assert [i["id"] for i in r.json()["items"]] == sorted(i["id"] for i in (a, b, c))
    assert fresh.req("GET", "/expenses", "u-emp-02").json() == {"items": [other]}


def test_spec003_ac2_list_empty(fresh):
    """SPEC-003-AC2"""
    r = fresh.req("GET", "/expenses", SUBMITTER)
    assert (r.status_code, r.json()) == (200, {"items": []})


@pytest.mark.parametrize("user", CHAIN)
def test_spec003_ac2_chain_member_list_excludes_subordinate_expenses(fresh, user):
    """SPEC-003-AC2: GET /expenses stays own-submissions-only for chain members."""
    submit(fresh)
    r = fresh.req("GET", "/expenses", user)
    assert (r.status_code, r.json()) == (200, {"items": []})


def test_spec003_ac2_chain_member_list_only_own(fresh):
    """SPEC-003-AC2"""
    submit(fresh)
    mine = submit(fresh, user=MGR, amount="7.00")
    assert fresh.req("GET", "/expenses", MGR).json() == {"items": [mine]}


def test_spec003_ac2_get_as_submitter(svc):
    """SPEC-003-AC2"""
    e = submit(svc)
    r = svc.req("GET", f"/expenses/{e['id']}", SUBMITTER)
    assert (r.status_code, r.json()) == (200, e)


@pytest.mark.parametrize("user", CHAIN)
def test_spec003_ac2_get_as_chain_member(svc, user):
    """SPEC-003-AC2"""
    e = submit(svc)
    r = svc.req("GET", f"/expenses/{e['id']}", user)
    assert (r.status_code, r.json()) == (200, e)


@pytest.mark.parametrize("user", OUTSIDERS)
def test_spec003_ac2_get_as_outsider_is_404(svc, user):
    """SPEC-003-AC2"""
    e = submit(svc)
    err(svc.req("GET", f"/expenses/{e['id']}", user), 404, "not_found")
    err(svc.req("GET", f"/expenses/{e['id']}/audit", user), 404, "not_found")


def test_spec003_ac2_subordinate_cannot_see_manager_expense(svc):
    """SPEC-003-AC2: visibility runs up the chain only."""
    e = submit(svc, user=MGR)
    err(svc.req("GET", f"/expenses/{e['id']}", SUBMITTER), 404, "not_found")
    assert svc.req("GET", f"/expenses/{e['id']}", VP).status_code == 200


@pytest.mark.parametrize("path", ["/expenses/999999", "/expenses/0", "/expenses/abc",
                                  "/expenses/-1", "/expenses/1.0", "/expenses/99999999999999999999999"])
def test_spec003_ac2_nonexistent_is_404(svc, path):
    """SPEC-003-AC2"""
    err(svc.req("GET", path, SUBMITTER), 404, "not_found")
    err(svc.req("GET", path + "/audit", SUBMITTER), 404, "not_found")


def test_spec003_ac2_id_must_be_exact_decimal_form(fresh):
    """SPEC-003-AC2"""
    e = submit(fresh)
    assert e["id"] == 1
    for p in ["01", "1.0", "+1", "%201", "1%20", "0001"]:
        err(fresh.req("GET", f"/expenses/{p}", SUBMITTER), 404, "not_found")
    assert fresh.req("GET", "/expenses/1", SUBMITTER).status_code == 200


@pytest.mark.parametrize("user", [SUBMITTER] + CHAIN)
def test_spec003_ac2_audit_as_submitter_and_chain(svc, user):
    """SPEC-003-AC2"""
    e = submit(svc)
    r = svc.req("GET", f"/expenses/{e['id']}/audit", user)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/json")
    items = r.json()["items"]
    assert strip_at(items) == [{
        "seq": 1, "event": "submitted", "actor_id": SUBMITTER, "from_status": None,
        "to_status": "pending", "assigned_to": MGR, "reason": None}]


def test_spec003_ac2_audit_seq_gapless_and_timestamps_ordered(svc):
    """SPEC-003-AC2"""
    e = submit(svc, amount="6000.00")
    assert approve(svc, e["id"], MGR).status_code == 200
    assert approve(svc, e["id"], VP).status_code == 200
    items = events(svc, e["id"], SUBMITTER)
    assert [i["seq"] for i in items] == [1, 2, 3]
    ats = [i["at"] for i in items]
    assert ats == sorted(ats)


def test_spec003_ac2_reads_record_nothing(svc):
    """SPEC-003-AC2"""
    e = submit(svc)
    for _ in range(2):
        svc.req("GET", f"/expenses/{e['id']}", MGR)
        svc.req("GET", "/expenses", SUBMITTER)
        svc.req("GET", "/approvals", MGR)
    assert len(events(svc, e["id"], SUBMITTER)) == 1


def test_spec003_ac2_visibility_unchanged_after_final(svc):
    """SPEC-003-AC2"""
    e = submit(svc)
    approve(svc, e["id"], MGR)
    for u in [SUBMITTER] + CHAIN:
        assert svc.req("GET", f"/expenses/{e['id']}", u).json()["status"] == "approved"
    err(svc.req("GET", f"/expenses/{e['id']}", "u-mgr-fin"), 404, "not_found")
