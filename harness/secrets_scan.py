"""Secret scan for archived transcripts and for anything about to be committed.

Only real token shapes count (fix round 2 ruling), so ordinary app code such as
`SECRET_KEY = os.environ.get(...)` or `SORT_KEY = operator.itemgetter(0)` never trips it:
- an Anthropic token ("sk" "-ant-...", spelled split here so this file does not match itself);
- a GitHub token `gh[pousr]_` + 30 or more characters, or a `github_pat_...` token;
- a 20-or-more-character prefix of the harness's own token (CLSDD_CLAUDE_TOKEN);
- the exact value (8 or more characters) of any credential-named variable in the operator's
  environment: a name containing TOKEN, KEY, SECRET or PASSWORD, or PAT as a `_`-separated part
  (so PATH and PATHEXT are not credentials).

Session path (`claude_run.archive_transcripts`): each match is replaced by
`[REDACTED:<pattern>]` in the archived copy; the session is kept and recorded with
`secret_redacted=true`, and a loud warning names the pattern, never the match.

`python -m harness scan-secrets [--strict] <dir>` matches the same shapes and exits 1 on a hit
(the gate before committing runs/, plan Task 8 Step 3). `--strict` adds the generic env-style
assignment patterns (`*_TOKEN=`, `*_KEY=`, `*SECRET*=`, `*PASSWORD*=`) as warnings only.
"""
from __future__ import annotations

import os
import re
import sys
from collections.abc import Mapping
from pathlib import Path

# real token shapes; each regex covers the whole token so redaction removes all of it
PATTERNS: tuple[tuple[str, re.Pattern], ...] = (
    ("anthropic-token", re.compile(rb"sk" + rb"-ant-[A-Za-z0-9_\-]*")),
    ("github-token", re.compile(rb"\bgh[pousr]_[A-Za-z0-9]{30,}")),
    ("github-pat", re.compile(rb"github_pat_[A-Za-z0-9_]+")),
)
_VALUE = rb"\s*=\s*[\"']?[A-Za-z0-9_\-./+]{8,}"
STRICT_PATTERNS: tuple[tuple[str, re.Pattern], ...] = (
    ("token-or-key-assignment", re.compile(rb"\b[A-Z0-9_]*(?:_TOKEN|_KEY)" + _VALUE)),
    ("secret-assignment", re.compile(rb"\b[A-Z0-9_]*SECRET[A-Z0-9_]*" + _VALUE)),
    ("password-assignment", re.compile(rb"\b[A-Z0-9_]*PASSWORD[A-Z0-9_]*" + _VALUE)),
)
TOKEN_PREFIX = 20
ENV_VALUE_MIN = 8
_CRED_NAME = re.compile(r"TOKEN|KEY|SECRET|PASSWORD|(?:^|_)PAT(?:_|$)")


class SecretFound(RuntimeError):
    """A secret pattern matched; the message names files and patterns, never the match."""


def credential_values(env: Mapping[str, str] | None = None) -> list[bytes]:
    """Exact values (>= 8 chars) of the credential-named variables in env (default: os.environ),
    longest first so a value never leaves a tail of a longer one behind."""
    env = os.environ if env is None else env
    vals = {v.encode("utf-8") for k, v in env.items()
            if v and len(v) >= ENV_VALUE_MIN and _CRED_NAME.search(k.upper())}
    return sorted(vals, key=len, reverse=True)


def _rules(token: str | None, env: Mapping[str, str] | None) -> list[tuple[str, re.Pattern]]:
    rules = list(PATTERNS)
    if token and len(token) >= TOKEN_PREFIX:
        rules.append(("harness-token-prefix",
                      re.compile(re.escape(token[:TOKEN_PREFIX].encode("utf-8"))
                                 + rb"[A-Za-z0-9_\-.]*")))
    vals = credential_values(env) if env is not None else []
    if vals:
        rules.append(("operator-env-credential",
                      re.compile(b"|".join(re.escape(v) for v in vals))))
    return rules


def scan_bytes(data: bytes, token: str | None = None, env: Mapping[str, str] | None = None,
               strict: bool = False) -> list[str]:
    """Names of the real-token patterns found in data (plus the strict warnings if asked)."""
    hits = [name for name, rx in _rules(token, env) if rx.search(data)]
    if strict:
        hits += [name for name, rx in STRICT_PATTERNS if rx.search(data)]
    return hits


def redact_bytes(data: bytes, token: str | None = None,
                 env: Mapping[str, str] | None = None) -> tuple[bytes, list[str]]:
    """Replace every real-token match with [REDACTED:<pattern>]; (new data, pattern names)."""
    names = []
    for name, rx in _rules(token, env):
        data, n = rx.subn(b"[REDACTED:" + name.encode() + b"]", data)
        if n:
            names.append(name)
    return data, names


def scan_dir(root: Path, token: str | None = None, env: Mapping[str, str] | None = None,
             strict: bool = False) -> list[tuple[str, str]]:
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
        out += [(rel, name) for name in scan_bytes(data, token, env, strict)]
    return out


def main(argv: list[str]) -> int:
    strict = "--strict" in argv
    argv = [a for a in argv if a != "--strict"]
    if len(argv) != 1:
        print("usage: python -m harness scan-secrets [--strict] <dir>", file=sys.stderr)
        return 2
    root = Path(argv[0])
    if not root.exists():
        print(f"scan-secrets: {root} does not exist", file=sys.stderr)
        return 2
    hits = scan_dir(root, os.environ.get("CLSDD_CLAUDE_TOKEN"), os.environ)
    for rel, name in hits:
        print(f"{rel}: {name}")
    if strict:
        strict_names = {n for n, _ in STRICT_PATTERNS}
        for rel, name in scan_dir(root, strict=True):
            if name in strict_names:
                print(f"warning (strict, not a failure): {rel}: {name}")
    print(f"scan-secrets: {len(hits)} hit(s) under {root}" if hits
          else f"scan-secrets: clean ({root})")
    return 1 if hits else 0
