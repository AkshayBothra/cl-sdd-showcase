import argparse
import json

from .server import make_server
from .store import Store


def main():
    p = argparse.ArgumentParser(prog="python -m app")
    p.add_argument("--port", type=int, required=True)
    p.add_argument("--db", required=True)
    p.add_argument("--seed", required=True)
    a = p.parse_args()
    with open(a.seed, encoding="utf-8") as f:
        seed = json.load(f)
    users = {
        u["id"]: {"manager_id": u.get("manager_id"), "approval_limit_usd": u.get("approval_limit_usd", "0")}
        for u in seed["users"]
    }
    store = Store(a.db, seed["fx_to_usd"], users, seed.get("two_level_threshold_usd"))
    srv = make_server(a.port, store, set(users))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


main()
