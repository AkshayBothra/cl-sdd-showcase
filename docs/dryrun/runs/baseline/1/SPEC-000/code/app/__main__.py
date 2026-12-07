import argparse
import sqlite3

import uvicorn

from app.main import app


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--db", required=True)
    parser.add_argument("--seed", required=True)
    args = parser.parse_args()

    sqlite3.connect(args.db).close()
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
