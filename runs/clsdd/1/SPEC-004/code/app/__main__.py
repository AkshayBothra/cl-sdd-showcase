import argparse

from .server import make_server


def main():
    p = argparse.ArgumentParser(prog="app")
    p.add_argument("--port", type=int, required=True)
    p.add_argument("--db", required=True)
    p.add_argument("--seed", required=True)
    a = p.parse_args()
    srv = make_server(a.port, a.db, a.seed)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
