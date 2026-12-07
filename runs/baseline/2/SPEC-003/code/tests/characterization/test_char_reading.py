"""Locks SPEC-001 AC5-AC7 and SPEC-002 AC6 (FR2)."""
import httpx
import pytest

from conftest import start
from helpers import *  # noqa: F401,F403


def test_list_empty_and_own_only_ordered(svc):
    assert get(svc, "/expenses", E1).json() == {"items": []}
    a = new(svc, E1, amount="1.00")
    b = new(svc, E2, amount="2.00")
    c = new(svc, E1, amount="3.00")
    r = get(svc, "/expenses", E1)
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/json")
    assert r.json() == {"items": [a, c]}
    assert get(svc, "/expenses", E2).json() == {"items": [b]}


def test_manager_list_excludes_reports_expenses(svc):
    new(svc, E1)
    assert get(svc, "/expenses", MGR).json() == {"items": []}
    m = new(svc, MGR)
    assert get(svc, "/expenses", MGR).json() == {"items": [m]}
    assert get(svc, "/expenses", CEO).json() == {"items": []}


def test_read_as_submitter(svc):
    e = new(svc)
    r = get(svc, f"/expenses/{e['id']}", E1)
    assert r.status_code == 200 and r.json() == e
    check_expense(r.json())
    a = get(svc, f"/expenses/{e['id']}/audit", E1)
    assert a.status_code == 200
    evs = a.json()["items"]
    assert len(evs) == 1
    check_events(evs)
    assert ev_tuple(evs[0]) == (1, "submitted", E1, None, "pending", MGR, None)


@pytest.mark.parametrize("viewer", [MGR, VP, CEO])
def test_read_as_chain_member(svc, viewer):
    e = new(svc)
    assert get(svc, f"/expenses/{e['id']}", viewer).json() == e
    assert get(svc, f"/expenses/{e['id']}/audit", viewer).json()["items"] == events(svc, e["id"])


@pytest.mark.parametrize("viewer", [E2, FIN, ZERO, E4, E7])
def test_outsider_gets_404(svc, viewer):
    e = new(svc)
    check_err(get(svc, f"/expenses/{e['id']}", viewer), 404, "not_found")
    check_err(get(svc, f"/expenses/{e['id']}/audit", viewer), 404, "not_found")


def test_chain_is_per_submitter(svc):
    e = new(svc, E7)  # chain: zero -> eng -> vp -> ceo
    for v in (ZERO, MGR, VP, CEO):
        assert get(svc, f"/expenses/{e['id']}", v).status_code == 200
    for v in (FIN, E1, E6):
        assert get(svc, f"/expenses/{e['id']}", v).status_code == 404
    e2 = new(svc, E5)  # chain: fin -> vp -> ceo
    assert get(svc, f"/expenses/{e2['id']}", MGR).status_code == 404
    assert get(svc, f"/expenses/{e2['id']}", FIN).status_code == 200


def test_submitter_without_manager(svc):
    e = new(svc, CEO)
    assert get(svc, f"/expenses/{e['id']}", CEO).json() == e
    check_err(get(svc, f"/expenses/{e['id']}", VP), 404, "not_found")


@pytest.mark.parametrize("p", ["999", "0", "-1", "01", "1.0", "abc", "%201", "99999999999999999999999"])
def test_bad_ids_404(svc, p):
    new(svc)
    check_err(get(svc, "/expenses/" + p, E1), 404, "not_found")
    check_err(get(svc, "/expenses/" + p + "/audit", E1), 404, "not_found")


def test_reading_records_nothing(svc):
    e = new(svc)
    for _ in range(2):
        get(svc, f"/expenses/{e['id']}", E1)
        get(svc, "/expenses", E1)
        get(svc, f"/expenses/{e['id']}/audit", MGR)
        get(svc, "/approvals", MGR)
    assert len(events(svc, e["id"])) == 1


def test_data_survives_restart(tmp_path):
    db = tmp_path / "persist.db"
    p, url = start(db)
    try:
        e = new(url)
    finally:
        p.kill()
        p.wait()
    p, url = start(db)
    try:
        assert get(url, f"/expenses/{e['id']}", E1).json() == e
        assert len(events(url, e["id"])) == 1
        assert new(url)["id"] == e["id"] + 1
    finally:
        p.kill()
        p.wait()
