import json
import re
from decimal import Decimal
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SKEL = REPO / "skeleton"


def _seed():
    return json.loads((SKEL / "seed" / "org.json").read_text(encoding="utf-8"))


def _money_ok(s):
    assert isinstance(s, str), s
    d = Decimal(s)
    assert d == d.quantize(Decimal("0.01")), s


def test_seed_shape():
    seed = _seed()
    users = {u["id"]: u for u in seed["users"]}
    assert len(users) == len(seed["users"])
    for u in users.values():
        assert u["id"].startswith("u-")
        if u["manager_id"] is not None:
            assert u["manager_id"] in users
    depth = {}
    for uid in users:
        seen, cur, n = set(), uid, 1
        while users[cur]["manager_id"] is not None:
            assert cur not in seen, "cycle"
            seen.add(cur)
            cur = users[cur]["manager_id"]
            n += 1
        depth[uid] = n
    assert max(depth.values()) >= 3
    managers = {u["manager_id"] for u in users.values() if u["manager_id"]}
    assert len([u for u in users if u not in managers]) >= 8
    for u in users.values():
        _money_ok(u["approval_limit_usd"])
    assert any(Decimal(u["approval_limit_usd"]) == 0 and u["id"] in managers
               for u in users.values())
    assert seed["fx_to_usd"]["USD"] == "1"
    for cur in ("EUR", "GBP", "INR"):
        d = Decimal(seed["fx_to_usd"][cur])
        assert d > 0 and d == d.quantize(Decimal("0.0001"))
    _money_ok(seed["two_level_threshold_usd"])
    assert seed["two_level_threshold_usd"] == "1000.00"


def test_requirements_pinned():
    lines = [l.strip() for l in (SKEL / "requirements.txt").read_text().splitlines() if l.strip()]
    assert lines
    for l in lines:
        assert re.fullmatch(r"[A-Za-z0-9_.\-]+==[A-Za-z0-9_.\-]+", l), l
    assert {l.split("==")[0] for l in lines} >= {"fastapi", "uvicorn", "httpx", "pytest"}


def test_skeleton_has_no_clsdd_or_referee():
    for p in SKEL.rglob("*"):
        rel = str(p.relative_to(SKEL))
        for bad in ("cl-sdd", "CLAUDE", "AGENTS", "referee"):
            assert bad not in rel, rel
