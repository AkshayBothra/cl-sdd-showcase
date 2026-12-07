"""Out-of-bounds audit of a session transcript: the compensating control for an unconfined shell.

`--allowedTools` does not confine Bash or PowerShell (docs/tool-confinement.md), so after every
session the harness reads the archived transcript jsonl and extracts each tool call's paths:
Read / Write / Edit / NotebookEdit file paths, Glob and Grep paths (and absolute patterns), any
other tool's `path`-like input, and path-like tokens inside Bash / PowerShell commands.

Classification of each path:
  contaminated  it names the showcase repo (any spelling: C:\\..., c:/..., /c/..., /mnt/c/...,
                any case, or the repo's directory name) or has `referee` as a path component.
                The arm run is aborted.
  outside       it lies outside the workspace, the arm venv, the temp root and the session's
                config dir (e.g. C:\\Users\\..., C:\\Program Files). Tabulated only.
Paths inside the allowed roots are not recorded.

Command parsing is a heuristic (documented in docs/tool-confinement.md): a command is checked
as a whole for contamination, and absolute Windows paths, Git Bash / POSIX system paths, `~`
paths, home-directory environment variables and `..` paths that leave the session cwd are
extracted as accesses.
"""
from __future__ import annotations

import json
import posixpath
import re
from dataclasses import dataclass
from pathlib import Path

REPO_DIR_NAME = "cl-sdd-showcase"
COLUMNS = ["arm", "run", "spec", "cycle", "session", "tool", "path", "classification"]
SHELL_TOOLS = ("Bash", "PowerShell")
_PATH_KEYS = ("file_path", "path", "notebook_path")
_NULL_DEVICES = {"/dev/null", "nul", "/dev/stdout", "/dev/stderr", "/dev/stdin"}

_STOP = r"\s\"'`|;&<>(){}\[\],"
_URL = re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s\"'`]+", re.I)
_WIN = re.compile(rf"(?<![\w])[a-z]:[\\/][^{_STOP}]*", re.I)
_UNC = re.compile(rf"(?<![\w])\\\\[^{_STOP}]+", re.I)
_POSIX = re.compile(rf"(?<![\w.~:/\\-])/(?:mnt/[a-z]|[a-z](?=/|[{_STOP}]|$)|tmp|etc|usr|home|var"
                    rf"|opt|proc|root|dev|bin|sbin|lib|Users|Program Files)(?:/[^{_STOP}]*)?",
                    re.I)
_HOME = re.compile(rf"(?<![\w~])~(?:[\\/][^{_STOP}]*)?")
_ENVREF = re.compile(r"\$env:(?:USERPROFILE|HOMEPATH|HOMEDRIVE|HOME|APPDATA|LOCALAPPDATA"
                     r"|ProgramFiles|ProgramData|ProgramW6432)\b"
                     r"|%(?:USERPROFILE|HOMEPATH|HOMEDRIVE|APPDATA|LOCALAPPDATA|ProgramFiles"
                     r"|ProgramData)%"
                     r"|\$\{?(?:HOME|USERPROFILE|APPDATA|LOCALAPPDATA)\b", re.I)
_DOTDOT = re.compile(rf"(?<![\w.])\.\.(?:[\\/][^{_STOP}]*)?")
_COMPONENT_SPLIT = re.compile(r"[\\/\s\"'`=;,|&()<>{}\[\]:*?]+")


@dataclass(frozen=True)
class Access:
    tool: str
    path: str
    classification: str  # "contaminated" | "outside"


def norm(p: str) -> str:
    """Lower-case, forward slashes, no duplicate or trailing slash; /c/x and /mnt/c/x -> c:/x."""
    s = str(p).strip().strip("\"'").lower().replace("\\", "/")
    s = re.sub(r"/{2,}", "/", s)
    m = re.match(r"^/(?:mnt/)?([a-z])(/.*)?$", s)
    if m:
        s = f"{m.group(1)}:{m.group(2) or '/'}"
    if len(s) > 1 and s.endswith("/") and not re.fullmatch(r"[a-z]:/", s):
        s = s.rstrip("/")
    return s


def _is_abs(n: str) -> bool:
    return bool(re.match(r"^[a-z]:/", n)) or n.startswith("/")


def _inside(n: str, root: str) -> bool:
    return n == root or n.startswith(root.rstrip("/") + "/")


class Auditor:
    def __init__(self, repo: Path, allowed: list[Path], cwd: Path):
        self.repo = norm(str(repo))
        self.allowed = [norm(str(a)) for a in allowed if a]
        self.cwd = norm(str(cwd))

    # -- classification -------------------------------------------------
    def contaminated(self, text: str) -> bool:
        n = norm(text)
        if self.repo in n or REPO_DIR_NAME in n:
            return True
        return "referee" in _COMPONENT_SPLIT.split(n)

    def resolve(self, raw: str, cwd: str | None = None) -> str:
        n = norm(raw)
        if not _is_abs(n):
            n = posixpath.normpath(f"{norm(cwd) if cwd else self.cwd}/{n}")
        return n

    def classify(self, raw: str, cwd: str | None = None) -> str | None:
        """'contaminated', 'outside' or None (inside the allowed roots, or a null device)."""
        if not str(raw).strip():
            return None
        if str(raw).strip()[0] in "$%~":  # home dir / env var reference: never in bounds
            return "contaminated" if self.contaminated(raw) else "outside"
        resolved = self.resolve(raw, cwd)
        if self.contaminated(raw) or self.contaminated(resolved):
            return "contaminated"
        if norm(raw) in _NULL_DEVICES or resolved in _NULL_DEVICES:
            return None
        if any(_inside(resolved, root) for root in self.allowed):
            return None
        return "outside"

    # -- extraction -----------------------------------------------------
    @staticmethod
    def command_paths(command: str) -> list[str]:
        text = _URL.sub(" ", command)
        found: list[str] = []
        for rx in (_WIN, _UNC, _POSIX, _HOME, _ENVREF, _DOTDOT):
            found += [m.group(0).rstrip(".:") for m in rx.finditer(text)]
        return found

    def tool_accesses(self, name: str, inp: dict, cwd: str | None) -> list[Access]:
        out: list[Access] = []

        def add(path: str, how: str | None = None) -> None:
            c = how or self.classify(path, cwd)
            if c:
                out.append(Access(name, str(path), c))

        if not isinstance(inp, dict):
            return out
        if name in SHELL_TOOLS:
            cmd = str(inp.get("command") or "")
            hits = []
            for p in self.command_paths(cmd):
                c = self.classify(p, cwd)
                if c:
                    hits.append(Access(name, p, c))
            out += hits
            if self.contaminated(cmd) and not any(a.classification == "contaminated" for a in hits):
                out.append(Access(name, cmd[:300], "contaminated"))
            return out
        for key in _PATH_KEYS:
            v = inp.get(key)
            if isinstance(v, str) and v.strip():
                add(v)
        for key in ("pattern", "glob"):
            v = inp.get(key)
            if not isinstance(v, str) or not v.strip() or name not in ("Glob", "Grep"):
                continue
            if self.contaminated(v):
                add(v, "contaminated")
            elif name == "Glob" and _is_abs(norm(v)):
                add(v)
        return out


def _tool_uses(path: Path):
    """(tool name, input, cwd) for every tool_use block of every assistant entry."""
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if not isinstance(e, dict) or e.get("type") != "assistant":
                continue
            content = (e.get("message") or {}).get("content")
            if not isinstance(content, list):
                continue
            for b in content:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    yield str(b.get("name") or ""), b.get("input") or {}, e.get("cwd")


def audit_files(files: list[Path], repo: Path, allowed: list[Path], cwd: Path) -> list[Access]:
    """Every out-of-bounds access in the transcripts, de-duplicated, in first-seen order."""
    a = Auditor(repo, allowed, cwd)
    seen: dict[Access, None] = {}
    for f in files:
        for name, inp, entry_cwd in _tool_uses(Path(f)):
            for acc in a.tool_accesses(name, inp, entry_cwd):
                seen.setdefault(acc, None)
    return list(seen)
