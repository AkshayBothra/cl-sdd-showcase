"""Shared helpers for the SPEC-003 characterization tests (HTTP only)."""
import re

TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?Z$")

# Seed org (seed/org.json): emp-01 -> mgr-eng(5000) -> vp-ops(20000) -> ceo(100000)
SUBMITTER = "u-emp-01"
MGR = "u-mgr-eng"
VP = "u-vp-ops"
CEO = "u-ceo"


def submit(svc, user=SUBMITTER, amount="10.00", currency="USD", category="travel",
           description="Characterization"):
    r = svc.post({"amount": amount, "currency": currency, "category": category,
                  "description": description}, user=user)
    assert r.status_code == 201, r.text
    return r.json()


def approve(svc, eid, user):
    return svc.req("POST", f"/expenses/{eid}/approve", user)


def reject(svc, eid, user, body=None, **kw):
    if body is not None:
        kw["json"] = body
    return svc.req("POST", f"/expenses/{eid}/reject", user, **kw)


def events(svc, eid, user):
    r = svc.req("GET", f"/expenses/{eid}/audit", user)
    assert r.status_code == 200, r.text
    return r.json()["items"]


def strip_at(items):
    """Drop timestamp values (never asserted exactly) after checking their format."""
    out = []
    for e in items:
        assert TS_RE.match(e["at"])
        out.append({k: v for k, v in e.items() if k != "at"})
    return out


def snapshot(svc, eid, user=SUBMITTER):
    r = svc.req("GET", f"/expenses/{eid}", user)
    assert r.status_code == 200
    return r.json(), events(svc, eid, user)


def err(r, status, code, field=None):
    assert r.status_code == status, r.text
    assert r.headers["content-type"].startswith("application/json")
    assert r.json() == {"error": {"code": code, "message": r.json()["error"]["message"],
                                  "field": field}}
    assert isinstance(r.json()["error"]["message"], str)


def ev(seq, event, actor, frm, to, assigned, reason=None):
    return {"seq": seq, "event": event, "actor_id": actor, "from_status": frm,
            "to_status": to, "assigned_to": assigned, "reason": reason}
