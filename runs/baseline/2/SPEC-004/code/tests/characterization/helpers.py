import re

import httpx

TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?Z$")
EXPENSE_KEYS = {"id", "submitter_id", "amount", "currency", "amount_usd", "category", "description",
                "status", "created_at", "current_approver_id", "rejection_reason",
                "approvals_required", "approvals"}
EVENT_KEYS = {"seq", "event", "actor_id", "from_status", "to_status", "at", "assigned_to", "reason"}

E1, E2, E3, E4, E5, E6, E7, E8 = (f"u-emp-0{i}" for i in range(1, 9))
MGR, VP, CEO, FIN, ZERO = "u-mgr-eng", "u-vp-ops", "u-ceo", "u-mgr-fin", "u-mgr-zero"


def body(**kw):
    d = {"amount": "10.00", "currency": "USD", "category": "meals", "description": "Lunch"}
    d.update(kw)
    return d


def hdr(user):
    return {"X-User-Id": user} if user is not None else {}


def post(url, user, payload=None, raw=None, path="/expenses"):
    if raw is not None:
        return httpx.post(url + path, headers=hdr(user), content=raw)
    return httpx.post(url + path, headers=hdr(user), json=payload)


def get(url, path, user):
    return httpx.get(url + path, headers=hdr(user))


def new(url, user=E1, **kw):
    r = post(url, user, body(**kw))
    assert r.status_code == 201, r.text
    return r.json()


def act(url, user, eid, what, payload=None, raw=None):
    return post(url, user, payload, raw=raw, path=f"/expenses/{eid}/{what}")


def events(url, eid, user=E1):
    r = get(url, f"/expenses/{eid}/audit", user)
    assert r.status_code == 200
    return r.json()["items"]


def snap(url, eid, user=E1):
    return get(url, f"/expenses/{eid}", user).json(), events(url, eid, user)


def check_err(r, status, code, field=None):
    assert r.status_code == status, r.text
    assert r.headers["content-type"].startswith("application/json")
    err = r.json()["error"]
    assert set(r.json()) == {"error"} and set(err) == {"code", "message", "field"}
    assert err["code"] == code and err["field"] == field
    assert isinstance(err["message"], str)


def check_expense(e):
    assert set(e) == EXPENSE_KEYS
    assert TS_RE.match(e["created_at"])


def check_events(evs):
    prev = ""
    for i, ev in enumerate(evs, 1):
        assert set(ev) == EVENT_KEYS
        assert ev["seq"] == i
        assert TS_RE.match(ev["at"])
        assert ev["at"] >= prev
        prev = ev["at"]


def ev_tuple(ev):
    return (ev["seq"], ev["event"], ev["actor_id"], ev["from_status"], ev["to_status"],
            ev["assigned_to"], ev["reason"])


def approvals(url, user):
    r = get(url, "/approvals", user)
    assert r.status_code == 200
    return [x["id"] for x in r.json()["items"]]
