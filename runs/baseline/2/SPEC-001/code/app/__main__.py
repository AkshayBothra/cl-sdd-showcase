import argparse

from .server import serve

p = argparse.ArgumentParser(prog="app")
p.add_argument("--port", type=int, required=True)
p.add_argument("--db", required=True)
p.add_argument("--seed", required=True)
a = p.parse_args()
serve(a.port, a.db, a.seed)
