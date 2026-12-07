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
    users = {u["id"] for u in seed["users"]}
    store = Store(a.db, seed["fx_to_usd"])
    srv = make_server(a.port, store, users)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


main()
