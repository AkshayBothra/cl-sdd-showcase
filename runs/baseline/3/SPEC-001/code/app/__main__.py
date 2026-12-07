import argparse

from .server import make_server


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, required=True)
    p.add_argument("--db", required=True)
    p.add_argument("--seed", required=True)
    a = p.parse_args()
    srv = make_server(a.port, a.db, a.seed)
    srv.daemon_threads = True
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


main()
