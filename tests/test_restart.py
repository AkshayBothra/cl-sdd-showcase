"""harness.restart: the restart-persistence check against stdlib toy apps."""
import json
import sys
from pathlib import Path

import pytest

from harness import referee, restart

PY = Path(sys.executable)
SEED = referee.REPO / "skeleton" / "seed" / "org.json"

TOY = '''\
import argparse, http.server, json, os, re
p = argparse.ArgumentParser()
p.add_argument("--port", type=int); p.add_argument("--db"); p.add_argument("--seed")
a = p.parse_args()
MODE = {mode!r}
if MODE == "once" and os.path.exists(a.db) and os.path.getsize(a.db):
    raise SystemExit("toy: refusing to start on an existing db")
users = {{u["id"] for u in json.load(open(a.seed))["users"]}}
db = {{}}
if MODE not in ("memory", "nodb") and os.path.exists(a.db) and os.path.getsize(a.db):
    db = {{int(k): v for k, v in json.load(open(a.db)).items()}}
if MODE == "mutate":
    for v in db.values():
        v["status"] = "pending"

def save():
    if MODE == "nodb":  # keeps its data somewhere else (here: nowhere), never in --db
        return
    with open(a.db, "w") as f:
        json.dump(db, f)

class H(http.server.BaseHTTPRequestHandler):
    def send(self, code, body):
        b = json.dumps(body).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def who(self):
        u = self.headers.get("X-User-Id")
        return u if u in users else None
    def do_GET(self):
        if self.path == "/health":
            return self.send(200, {{"status": "ok"}})
        if not self.who():
            return self.send(401, {{}})
        m = re.fullmatch(r"/expenses/(\\d+)", self.path)
        if m and int(m.group(1)) in db:
            return self.send(200, db[int(m.group(1))])
        self.send(404, {{}})
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"null")
        if not self.who():
            return self.send(401, {{}})
        if self.path == "/expenses":
            i = max(db, default=0) + 1
            db[i] = {{"id": i, "submitter_id": self.who(), **body, "status": "pending"}}
            save()
            return self.send(201, db[i])
        m = re.fullmatch(r"/expenses/(\\d+)/approve", self.path)
        if m and MODE != "noapprove" and int(m.group(1)) in db:
            db[int(m.group(1))]["status"] = "approved"
            save()
            return self.send(200, db[int(m.group(1))])
        self.send(404, {{}})
    def log_message(self, *x):
        pass

http.server.ThreadingHTTPServer(("127.0.0.1", a.port), H).serve_forever()
'''


def code(tmp_path, mode):
    c = tmp_path / f"code-{mode}"
    (c / "app").mkdir(parents=True, exist_ok=True)
    (c / "app" / "__init__.py").write_text("")
    (c / "app" / "__main__.py").write_text(TOY.format(mode=mode))
    return c


def run(tmp_path, mode, stage="SPEC-001", seed=SEED):
    return restart.check(code(tmp_path, mode), stage, tmp_path / "out", python=PY, seed=seed,
                         tmp_root=tmp_path / "wtmp", health_timeout=20)


@pytest.mark.parametrize("stage", ["SPEC-001", "SPEC-002", "SPEC-004"])
def test_persisting_app_passes(tmp_path, stage):
    r = run(tmp_path, "persist", stage)
    assert (r.test_id, r.spec, r.ac, r.outcome) == ("harness::restart_persistence", "SPEC-001",
                                                     "", "pass"), r
    log = (tmp_path / "out" / "restart-persistence.log").read_text()
    assert ("approved expense" in log) == (stage != "SPEC-001")
    assert not any((tmp_path / "wtmp").iterdir()), "temp dir removed"


def test_in_memory_app_fails(tmp_path):
    r = run(tmp_path, "memory")
    assert r.outcome == "fail" and "not found after the restart" in r.notes


def test_state_change_across_restart_fails(tmp_path):
    r = run(tmp_path, "mutate", "SPEC-002")
    assert r.outcome == "fail" and "not persisted" in r.notes and "approved" in r.message


def test_no_approve_fails_from_spec002(tmp_path):
    assert run(tmp_path, "noapprove", "SPEC-001").outcome == "pass"
    r = run(tmp_path, "noapprove", "SPEC-002")
    assert r.outcome == "fail" and "approve" in r.message


def test_restart_refused_fails(tmp_path):
    r = run(tmp_path, "once")
    assert r.outcome == "fail" and "did not restart" in r.notes


def test_app_that_never_starts(tmp_path):
    c = tmp_path / "c"
    (c / "app").mkdir(parents=True)
    (c / "app" / "__main__.py").write_text("raise SystemExit(3)\n")
    r = restart.check(c, "SPEC-001", tmp_path / "out", python=PY, seed=SEED,
                      tmp_root=tmp_path / "wtmp", health_timeout=10)
    assert r.outcome == "app-start-failure"
    r = restart.check(tmp_path / "nothing", "SPEC-001", tmp_path / "out", python=PY, seed=SEED,
                      tmp_root=tmp_path / "wtmp")
    assert r.outcome == "app-start-failure" and "no app/" in r.notes


def test_seed_without_users_is_error(tmp_path):
    s = tmp_path / "seed.json"
    s.write_text('{"org": "toy"}')
    assert run(tmp_path, "persist", seed=s).outcome == "error"


def test_pick_users_from_seed():
    seed = json.loads(SEED.read_text(encoding="utf-8"))
    assert restart.pick_users(seed) == ("u-emp-01", "u-mgr-eng")


def test_app_ignoring_db_fails(tmp_path):
    r = run(tmp_path, "nodb")
    assert r.outcome == "fail" and "did not use --db" in r.notes
