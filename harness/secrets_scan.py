"""Secret scan for archived transcripts and for anything about to be committed.

`python -m harness scan-secrets <dir>` (mandatory before committing runs/, plan Task 8 Step 3)
prints `<file>: <pattern name>` per hit and exits 1; it never prints the matched text.

Patterns: an Anthropic token prefix ("sk" "-ant-", spelled split here so this file does not
match itself); env-style assignments of a value to a name
ending in _TOKEN or _KEY, or containing SECRET or PASSWORD (upper-case names, value >= 8
characters, not a `$` / `%` reference); GitHub tokens (gh[pousr]_..., github_pat_...); and a
20-character prefix of the harness's own token (CLSDD_CLAUDE_TOKEN) when it is that long.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

_VALUE = rb"\s*=\s*[\"']?[A-Za-z0-9_\-./+]{8,}"
PATTERNS: tuple[tuple[str, re.Pattern], ...] = (
    ("anthropic-token", re.compile(rb"sk" + rb"-ant-")),
    ("token-or-key-assignment", re.compile(rb"\b[A-Z0-9_]*(?:_TOKEN|_KEY)" + _VALUE)),
    ("secret-assignment", re.compile(rb"\b[A-Z0-9_]*SECRET[A-Z0-9_]*" + _VALUE)),
    ("password-assignment", re.compile(rb"\b[A-Z0-9_]*PASSWORD[A-Z0-9_]*" + _VALUE)),
    ("github-token", re.compile(rb"\bgh[pousr]_[A-Za-z0-9]{20,}")),
    ("github-pat", re.compile(rb"github_pat_[A-Za-z0-9_]{20,}")),
)
TOKEN_PREFIX = 20


class SecretFound(RuntimeError):
    """A secret pattern matched; the message names files and patterns, never the match."""


def scan_bytes(data: bytes, token: str | None = None) -> list[str]:
    hits = [name for name, rx in PATTERNS if rx.search(data)]
    if token and len(token) >= TOKEN_PREFIX and token[:TOKEN_PREFIX].encode("utf-8") in data:
        hits.append("harness-token-prefix")
    return hits


def scan_dir(root: Path, token: str | None = None) -> list[tuple[str, str]]:
    """[(file relative to root, pattern name)] for every file under root (.git skipped)."""
    root = Path(root)
    out = []
    for f in sorted(root.rglob("*")) if root.is_dir() else [root]:
        if not f.is_file() or (root.is_dir() and ".git" in f.relative_to(root).parts):
            continue
        try:
            data = f.read_bytes()
        except OSError:
            continue
        rel = f.relative_to(root).as_posix() if root.is_dir() else f.name
        out += [(rel, name) for name in scan_bytes(data, token)]
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: python -m harness scan-secrets <dir>", file=sys.stderr)
        return 2
    root = Path(argv[0])
    if not root.exists():
        print(f"scan-secrets: {root} does not exist", file=sys.stderr)
        return 2
    hits = scan_dir(root, os.environ.get("CLSDD_CLAUDE_TOKEN"))
    for rel, name in hits:
        print(f"{rel}: {name}")
    print(f"scan-secrets: {len(hits)} hit(s) under {root}" if hits
          else f"scan-secrets: clean ({root})")
    return 1 if hits else 0
