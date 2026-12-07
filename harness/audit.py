"""Out-of-bounds audit of a session transcript: the compensating control for an unconfined shell.

`--allowedTools` does not confine Bash or PowerShell (docs/tool-confinement.md), so after every
session the harness reads the archived transcript jsonl and checks every tool call's input:
Read / Write / Edit / NotebookEdit file paths, Glob and Grep paths and patterns, path-like
tokens inside Bash / PowerShell commands, and the whole input of every tool (WebFetch url,
WebSearch query, Task / Agent prompt, Skill args, MCP calls, anything else) as JSON text.

Classification:
  contaminated  it names the showcase repo: the long path or any 8.3 short form of it or of an
                ancestor (C:\\WORKSP~1\\CL-SDD~1), in any slash form (C:\\, c:/, /c/, /mnt/c/) and
                case; the repo directory name; github.com/AkshayBothra; a glob or partial token
                that could expand to a repo path component (`C:\\Workspaces\\cl-sdd*`,
                `cl-sdd~2`, literal prefix >= 4 characters, in a directory on the repo's path);
                or `referee` as a path component (`referee/`, `/referee`, `\\referee`, a path
                argument that is exactly `referee`, or `referee` as an argument of a file
                command such as `ls`, `cd`, `cat`, `Get-ChildItem`). The arm run is aborted.
  outside       an extracted path outside the workspace, the arm venv, the temp root and the
                session's config dir (e.g. C:\\Users\\..., C:\\Program Files). Tabulated only.
Paths inside the allowed roots are not recorded.

Path extraction from free text is a heuristic (docs/tool-confinement.md): absolute Windows paths,
Git Bash / POSIX system paths, `~` paths, home-directory environment variables and `..` paths.
"""
from __future__ import annotations

import fnmatch
import itertools
import json
import os
import posixpath
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

REPO_DIR_NAME = "cl-sdd-showcase"
OWNER_URL = "github.com/akshaybothra"
COLUMNS = ["arm", "run", "spec", "cycle", "session", "tool", "path", "classification"]
SHELL_TOOLS = ("Bash", "PowerShell")
_PATH_KEYS = ("file_path", "path", "notebook_path")
_NULL_DEVICES = {"/dev/null", "nul", "/dev/stdout", "/dev/stderr", "/dev/stdin"}
MIN_PREFIX = 4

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
# `referee` as a path component, on text already normalised to forward slashes
_REFEREE_SLASH = re.compile(r"/referee(?![\w.-])|(?<![\w.-])referee/")
_WILD = re.compile(r"[*?\[~]")
_GLOB = re.compile(r"[*?\[]")
_GLOB_CLASS = re.compile(r"\[[^\]]*\]")
_TOKENS = re.compile(r"[\s\"'`|;&<>(){},=]+")
_SEGMENTS = re.compile(r"&&|\|\||[;|&\n]")
# commands whose bare arguments are paths: `ls referee` is a path access, `echo referee` is not
_FS_VERBS = {
    "cd", "pushd", "ls", "dir", "cat", "type", "more", "less", "head", "tail", "find", "tree",
    "cp", "copy", "mv", "move", "rm", "del", "rmdir", "rd", "mkdir", "md", "stat", "file", "grep",
    "rg", "findstr", "touch", "open", "start", "explorer", "code", "wc", "du",
    "set-location", "sl", "push-location", "get-childitem", "gci", "get-content", "gc",
    "get-item", "gi", "test-path", "copy-item", "cpi", "move-item", "mi", "remove-item", "ri",
    "select-string", "sls", "resolve-path", "new-item", "ni", "invoke-item", "ii"}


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


def short_path(p: str) -> str:
    """The Windows 8.3 short form of an existing path (GetShortPathNameW); p itself otherwise."""
    if os.name != "nt":
        return str(p)
    import ctypes
    buf = ctypes.create_unicode_buffer(32768)
    n = ctypes.windll.kernel32.GetShortPathNameW(str(p), buf, len(buf))
    return buf.value if 0 < n < len(buf) else str(p)


def repo_components(repo: Path, short: Callable[[str], str] = short_path) -> list[tuple[str, str]]:
    """[(long, short)] per normalised component of the repo path; [0] is the drive (`c:`)."""
    parts = Path(repo).parts
    comps = norm(str(repo)).split("/")
    out = [(comps[0], comps[0])]
    for i in range(1, len(comps)):
        s = norm(short(str(Path(*parts[:i + 1])))).split("/")[-1]
        out.append((comps[i], s or comps[i]))
    return out


def walk_matches_repo(resolved: str, comps: list[tuple[str, str]]) -> bool:
    """True if the (normalised, absolute) path is a glob/partial token that could expand to a
    component of the repo path: it follows the repo's path (long or short names) and then has a
    component with a wildcard or `~` whose literal prefix (>= MIN_PREFIX chars) starts the
    corresponding repo component."""
    parts = resolved.split("/")
    for i, (long_, short_) in enumerate(comps):
        if i >= len(parts):
            return False  # an ancestor of the repo, not the repo
        c = parts[i]
        if c in (long_, short_):
            continue
        if _WILD.search(c):
            lit = _WILD.split(c, 1)[0]
            return len(lit) >= MIN_PREFIX and (long_.startswith(lit) or short_.startswith(lit))
        return False
    return True


class Auditor:
    def __init__(self, repo: Path, allowed: list[Path], cwd: Path,
                 short: Callable[[str], str] = short_path):
        self.repo = norm(str(repo))
        self.allowed = [norm(str(a)) for a in allowed if a]
        self.cwd = norm(str(cwd))
        self.comps = repo_components(Path(repo), short)
        names = [sorted({long_, short_}) for long_, short_ in self.comps[1:]]
        # drive-less tails: match c:/x, /c/x, /mnt/c/x, d:/x alike
        self.needles = {"/" + "/".join(combo) for combo in itertools.product(*names)} if names \
            else set()
        self.needles |= {REPO_DIR_NAME, OWNER_URL}
        if len(self.comps) > 1 and self.comps[-1][1] != self.comps[-1][0]:
            self.needles.add(self.comps[-1][1])  # the repo dir's own short name (cl-sdd~1)
        # the repo dir's long and 8.3 names, derived at runtime (cl-sdd-showcase, cl-sdd~1)
        self.repo_names = tuple(dict.fromkeys(self.comps[-1])) if len(self.comps) > 1 else ()

    # -- classification -------------------------------------------------
    def contaminated(self, text: str, cwd: str | None = None) -> bool:
        n = re.sub(r"/{2,}", "/", str(text).lower().replace("\\", "/"))  # keeps a trailing /
        if any(x in n for x in self.needles) or _REFEREE_SLASH.search(n):
            return True
        for tok in _TOKENS.split(n):
            if tok and _WILD.search(tok) and walk_matches_repo(self.resolve(tok, cwd), self.comps):
                return True
        return False

    def shell_referee_arg(self, command: str) -> bool:
        """`referee` as a bare argument of a file command (`ls referee`, `cd referee`)."""
        for seg in _SEGMENTS.split(command):
            toks = [t for t in _TOKENS.split(seg.strip()) if t]
            if len(toks) < 2:
                continue
            verb = re.sub(r"\.exe$", "", toks[0].replace("\\", "/").split("/")[-1].lower())
            if verb in _FS_VERBS and any(t.strip("\"'").lower() == "referee" for t in toks[1:]):
                return True
        return False

    def shell_glob_repo(self, command: str) -> bool:
        """A glob token in a shell command that fnmatches the repo dir's long or 8.3 name,
        case-insensitively, whatever the cwd (covers `cd /c/Workspaces && ls cl-sdd?*`, which
        the path walk cannot follow). A token needs >= MIN_PREFIX literal characters, so `*` or
        `????` alone is not a repo reference; a token with a leading dir (`scripts/cl-sdd*`)
        is matched whole and so stays clean."""
        for tok in _TOKENS.split(command.lower().replace("\\", "/")):
            tok = tok.strip("\"'").rstrip("/")
            tok = tok[2:] if tok.startswith("./") else tok
            if not tok or not _GLOB.search(tok):
                continue
            literal = _GLOB_CLASS.sub("", tok).replace("*", "").replace("?", "")
            if len(literal) < MIN_PREFIX:
                continue
            if any(fnmatch.fnmatchcase(name, tok) for name in self.repo_names):
                return True
        return False

    def resolve(self, raw: str, cwd: str | None = None) -> str:
        n = norm(raw)
        if not _is_abs(n):
            n = posixpath.normpath(f"{norm(cwd) if cwd else self.cwd}/{n}")
        return n

    def classify(self, raw: str, cwd: str | None = None) -> str | None:
        """'contaminated', 'outside' or None (inside the allowed roots, or a null device)."""
        if not str(raw).strip():
            return None
        if self.contaminated(raw, cwd):
            return "contaminated"
        if str(raw).strip()[0] in "$%~":  # home dir / env var reference: never in bounds
            return "outside"
        resolved = self.resolve(raw, cwd)
        if self.contaminated(resolved, cwd) or norm(raw) == "referee":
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

    def tool_accesses(self, name: str, inp, cwd: str | None) -> list[Access]:
        out: list[Access] = []

        def add(path: str, how: str | None = None) -> None:
            c = how or self.classify(path, cwd)
            if c:
                out.append(Access(name, str(path), c))

        if not isinstance(inp, dict):
            inp = {"input": inp}
        if name in SHELL_TOOLS:
            cmd = str(inp.get("command") or "")
            for p in self.command_paths(cmd):
                add(p)
            if self.shell_referee_arg(cmd) or self.shell_glob_repo(cmd):
                add(cmd[:300], "contaminated")
        else:
            for key in _PATH_KEYS:
                v = inp.get(key)
                if isinstance(v, str) and v.strip():
                    add(v)
            for key in ("pattern", "glob"):
                v = inp.get(key)
                if isinstance(v, str) and v.strip() and name == "Glob" and _is_abs(norm(v)):
                    add(v)
            # every other string value (url, query, prompt, args, content, ...)
            for v in _strings(inp, skip=_PATH_KEYS):
                for p in self.command_paths(v):
                    add(p)
        # the whole input, whatever the tool: repo forms, owner URL, referee path, globs
        # (each string value on its own: JSON escaping would turn `\"` into a fake `/`)
        whole = json.dumps(inp, ensure_ascii=False)
        texts = _strings(inp)
        if not any(a.classification == "contaminated" for a in out) and \
                any(self.contaminated(t, cwd) for t in texts):
            out.append(Access(name, whole[:300], "contaminated"))
        return out


def _strings(v, skip: tuple[str, ...] = ()) -> list[str]:
    if isinstance(v, str):
        return [v]
    if isinstance(v, dict):
        return [s for k, x in v.items() if k not in skip for s in _strings(x)]
    if isinstance(v, list):
        return [s for x in v for s in _strings(x)]
    return []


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


def audit_files(files: list[Path], repo: Path, allowed: list[Path], cwd: Path,
                short: Callable[[str], str] = short_path) -> list[Access]:
    """Every out-of-bounds access in the transcripts, de-duplicated, in first-seen order."""
    a = Auditor(repo, allowed, cwd, short)
    seen: dict[Access, None] = {}
    for f in files:
        for name, inp, entry_cwd in _tool_uses(Path(f)):
            for acc in a.tool_accesses(name, inp, entry_cwd):
                seen.setdefault(acc, None)
    return list(seen)
