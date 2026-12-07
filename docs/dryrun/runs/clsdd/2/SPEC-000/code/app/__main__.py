import argparse

from app.server import serve


def main():
    parser = argparse.ArgumentParser(prog="app")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--db", required=True)
    parser.add_argument("--seed", required=True)
    args = parser.parse_args()
    serve(args.port, args.db, args.seed)


if __name__ == "__main__":
    main()
