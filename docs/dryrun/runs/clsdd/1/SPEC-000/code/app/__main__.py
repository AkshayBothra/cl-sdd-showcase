import argparse
import json
import sqlite3
import sys
from pathlib import Path

import uvicorn

from .main import create_app


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m app")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--db", required=True)
    parser.add_argument("--seed", required=True)
    return parser.parse_args(argv)


def _ensure_db(path: str) -> None:
    sqlite3.connect(path).close()


def _read_seed(path: str) -> None:
    with Path(path).open(encoding="utf-8") as fh:
        json.load(fh)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    _read_seed(args.seed)
    _ensure_db(args.db)
    uvicorn.run(create_app(), host="127.0.0.1", port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
