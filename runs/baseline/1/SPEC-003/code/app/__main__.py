import argparse
from .server import run


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, required=True)
    p.add_argument("--db", required=True)
    p.add_argument("--seed", required=True)
    a = p.parse_args()
    run(a.port, a.db, a.seed)


main()
