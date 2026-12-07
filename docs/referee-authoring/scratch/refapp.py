"""Throwaway reference server used only to sanity-check the black-box tests.
usage: python refapp.py <port> <mode 1|2|4> <seed path>
"""
import json
import re
import sys
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading

PORT, MODE, SEED = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
seed = json.load(open(SEED, encoding="utf-8"))
USERS = {u["id"]: u for u in seed["users"]}
FX = {k: Decimal(v) for k, v in seed["fx_to_usd"].items()}
THRESH = Decimal(seed["two_level_threshold_usd"])
MONEY = re.compile(r"(0|[1-9][0-9]{0,8})\.[0-9]{2}")
CATS = {"travel", "meals", "lodging", "supplies", "software", "other"}
LOCK = threading.Lock()
EXP, EVENTS = {}, {}
NEXT = [1]


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def exact(e):
    return Decimal(e["amount"]) * FX[e["currency"]]


def chain(uid):
    out, m = [], USERS[uid].get("manager_id")
    while m:
        out.append(m)
        m = USERS[m].get("manager_id")
    return out


def visible(e, uid):
    if e["submitter_id"] == uid:
        return True
    return MODE >= 2 and uid in chain(e["submitter_id"])


def view(e):
    d = {k: e[k] for k in ("id", "submitter_id", "amount", "currency", "category",
                           "description", "status", "created_at")}
    d["amount_usd"] = str(exact(e).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    if MODE >= 2:
        d["current_approver_id"] = e["cur"]
        d["rejection_reason"] = e["rr"]
    if MODE >= 4:
        d["approvals_required"] = e["req"]
        d["approvals"] = list(e["apps"])
    return d


def ev_view(ev):
    d = dict(ev)
    if MODE < 2:
        d.pop("assigned_to"); d.pop("reason")
    return d


def add_event(e, event, actor, frm, to, reason=None):
    lst = EVENTS[e["id"]]
    lst.append({"seq": len(lst) + 1, "event": event, "actor_id": actor, "from_status": frm,
                "to_status": to, "assigned_to": e["cur"], "reason": reason, "at": now()})


def is_text(v):
    return isinstance(v, str) and 1 <= len(v) <= 500 and not v.isspace()


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def send(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def err(self, status, code, field=None):
        self.send(status, {"error": {"code": code, "message": code, "field": field}})

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        try:
            v = json.loads(raw.decode("utf-8"))
        except Exception:
            return None
        return v if isinstance(v, dict) else None

    def user(self):
        u = self.headers.get("X-User-Id")
        return u if u in USERS else None

    def find(self, sid, uid):
        if not re.fullmatch(r"[1-9][0-9]*", sid):
            return None
        e = EXP.get(int(sid))
        return e if e and visible(e, uid) else None

    def do_GET(self):
        p = self.path
        if p == "/health":
            return self.send(200, {"status": "ok"})
        uid = self.user()
        if uid is None:
            # still must drain nothing for GET
            return self.err(401, "unauthenticated")
        with LOCK:
            if p == "/expenses":
                return self.send(200, {"items": [view(e) for i, e in sorted(EXP.items())
                                                 if e["submitter_id"] == uid]})
            if p == "/approvals" and MODE >= 2:
                return self.send(200, {"items": [view(e) for i, e in sorted(EXP.items())
                                                 if e["status"] == "pending" and e["cur"] == uid]})
            m = re.fullmatch(r"/expenses/([^/]+)(/audit)?", p)
            if m:
                e = self.find(m.group(1), uid)
                if not e:
                    return self.err(404, "not_found")
                if m.group(2):
                    return self.send(200, {"items": [ev_view(x) for x in EVENTS[e["id"]]]})
                return self.send(200, view(e))
        self.err(404, "not_found")

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        uid = self.user()
        if uid is None:
            return self.err(401, "unauthenticated")
        try:
            b = json.loads(raw.decode("utf-8"))
            if not isinstance(b, dict):
                b = None
        except Exception:
            b = None
        with LOCK:
            if self.path == "/expenses":
                if b is None:
                    return self.err(422, "validation_error", None)
                a = b.get("amount")
                if not (isinstance(a, str) and MONEY.fullmatch(a) and Decimal(a) > 0):
                    return self.err(422, "validation_error", "amount")
                if b.get("currency") not in FX or not isinstance(b.get("currency"), str):
                    return self.err(422, "validation_error", "currency")
                if not isinstance(b.get("category"), str) or b["category"] not in CATS:
                    return self.err(422, "validation_error", "category")
                if not is_text(b.get("description")):
                    return self.err(422, "validation_error", "description")
                e = {"id": NEXT[0], "submitter_id": uid, "amount": a, "currency": b["currency"],
                     "category": b["category"], "description": b["description"],
                     "status": "pending", "created_at": now(),
                     "cur": USERS[uid].get("manager_id"), "rr": None, "apps": []}
                e["req"] = 2 if exact(e) >= THRESH else 1
                NEXT[0] += 1
                EXP[e["id"]] = e
                EVENTS[e["id"]] = []
                add_event(e, "submitted", uid, None, "pending")
                return self.send(201, view(e))
            m = re.fullmatch(r"/expenses/([^/]+)/(approve|reject)", self.path)
            if m and MODE >= 2:
                e = self.find(m.group(1), uid)
                if not e:
                    return self.err(404, "not_found")
                if e["submitter_id"] == uid:
                    return self.err(403, "forbidden")
                if e["status"] != "pending":
                    return self.err(409, "invalid_state")
                if e["cur"] != uid:
                    return self.err(403, "forbidden")
                mgr = USERS[uid].get("manager_id")
                if m.group(2) == "reject":
                    if b is None:
                        return self.err(422, "validation_error", None)
                    if not is_text(b.get("reason")):
                        return self.err(422, "validation_error", "reason")
                    e["status"], e["cur"], e["rr"] = "rejected", None, b["reason"]
                    add_event(e, "rejected", uid, "pending", "rejected", b["reason"])
                    return self.send(200, view(e))
                within = exact(e) <= Decimal(USERS[uid]["approval_limit_usd"])
                if not within:
                    if not mgr:
                        return self.err(403, "forbidden")
                    e["cur"] = mgr
                    add_event(e, "escalated", uid, "pending", "pending")
                    return self.send(200, view(e))
                req = e["req"] if MODE >= 4 else 1
                if len(e["apps"]) + 1 < req:
                    if not mgr:
                        return self.err(403, "forbidden")
                    e["apps"].append(uid)
                    e["cur"] = mgr
                    add_event(e, "first_approval", uid, "pending", "pending")
                    return self.send(200, view(e))
                e["apps"].append(uid)
                e["status"], e["cur"] = "approved", None
                add_event(e, "approved", uid, "pending", "approved")
                return self.send(200, view(e))
        self.err(404, "not_found")


ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
