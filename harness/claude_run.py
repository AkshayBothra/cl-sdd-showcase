"""Run one isolated `claude -p` session and record it."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from . import secrets_scan
from .env import ARM_VENV, venv_path_prefix

REPO = Path(__file__).resolve().parent.parent
PROMPTS = Path(__file__).resolve().parent / "prompts"
_IS_WINDOWS = os.name == "nt"
CONFIG_ROOT = Path(r"C:\work-cfg")

MCP_CONFIG = '{"mcpServers":{}}'
ALLOWED_TOOLS = "Read,Write,Edit,Glob,Grep,Bash(python:*),Bash(pytest:*),Bash(curl:*)"
# Same argv as CD-SDD's [adapters] claude-code, plus MCP lockdown. {model}/{budget} filled per run.
ARGV_TAIL = ["-p", "--output-format", "json", "--model", "{model}", "--max-budget-usd", "{budget}",
             "--permission-mode", "acceptEdits", "--allowedTools", ALLOWED_TOOLS,
             "--strict-mcp-config", "--mcp-config", MCP_CONFIG]

_INFRA_RE = re.compile(
    r"usage[ _-]?limit|rate[ _-]?limit|overloaded|limit reached|hit your limit"
    r"|API Error: (?:429|5\d\d)|overloaded_error|connection error|ECONNRESET|fetch failed"
    r"|\b401\b|oauth|authentication", re.I)
# The CLI cannot run this session at all (model unknown to this CLI version, CLI too old): a
# harness/config problem that retrying cannot fix, so it is never classed as infra.
CONFIG_RE = re.compile(
    r"does not support this model|or newer is required|unknown model|model .* not found"
    r"|invalid model", re.I)
_STDERR_TAIL = 500


@dataclass(frozen=True)
class SessionResult:
    ok: bool
    exit_code: int
    cost_usd: float | None
    duration_s: float
    num_turns: int | None
    session_id: str | None
    result_text: str
    infra_error: bool
    raw_path: Path
    config_error: bool = False
    cfg_dir: Path | None = None
    transcripts: dict | None = None   # archive manifest (archive_transcripts), if archived


def load_prompt(name: str, spec_id: str) -> str:
    return (PROMPTS / f"{name}.md").read_text(encoding="utf-8").replace("<ID>", spec_id)


def resolve_claude_cmd() -> list[str]:
    """Command prefix for the claude binary. HARNESS_CLAUDE_CMD (JSON list) overrides (tests)."""
    override = os.environ.get("HARNESS_CLAUDE_CMD")
    if override:
        return list(json.loads(override))
    exe = shutil.which("claude")
    if exe is None:
        sys.exit("claude binary not found on PATH")
    if exe.lower().endswith((".cmd", ".bat")):
        # npm shim: run the real executable it wraps, so argv (JSON with quotes) bypasses cmd.exe.
        m = re.search(r'"%dp0%\\([^"]+\.exe)"', Path(exe).read_text(errors="replace"))
        if m:
            real = Path(exe).parent / m.group(1)
            if real.is_file():
                return [str(real)]
    return [exe]


_VERSIONS: dict[tuple[str, ...], str | None] = {}


def cli_version() -> str | None:
    """`claude --version` of the binary this module runs; None if it cannot be read. Cached per
    process and per command, failures included: a failed read is never retried per session."""
    cmd = tuple(resolve_claude_cmd())
    if cmd not in _VERSIONS:
        try:
            r = subprocess.run([*cmd, "--version"], capture_output=True, text=True, timeout=60)
            _VERSIONS[cmd] = (r.stdout.strip() or None) if r.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            _VERSIONS[cmd] = None
    return _VERSIONS[cmd]


def _kill_tree(proc: subprocess.Popen) -> None:
    try:
        if _IS_WINDOWS:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                           capture_output=True, check=False)
        else:
            import signal
            os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, ProcessLookupError):
        pass
    try:
        proc.kill()
    except OSError:
        pass


def _fresh_config_dir(config_root: Path, run_id: str) -> Path:
    cfg = Path(config_root) / run_id
    if cfg.exists():
        shutil.rmtree(cfg)
    cfg.mkdir(parents=True)
    (cfg / "settings.json").write_text("{}", encoding="utf-8")
    return cfg


def archive_transcripts(cfg: Path, dest: Path, session_id: str | None = None,
                        redact: str | None = None) -> dict:
    """Copy every transcript jsonl under <cfg>/projects into dest (relative layout kept) and
    write dest/transcripts.json. Call it before the config dir is recreated or deleted.

    Real token shapes (secrets_scan: Anthropic / GitHub tokens, a prefix of `redact`, the
    operator's own credential values) are replaced by [REDACTED:<pattern>] in the copies; the
    session is kept and the manifest says secret_redacted=true. A loud warning names the
    pattern, never the match. Returns the manifest: files (relative to dest), session_found
    (a file named <session_id>.jsonl was among them), secret_redacted, redactions and a note
    when nothing was found."""
    src = Path(cfg) / "projects"
    dest = Path(dest)
    files = sorted(src.rglob("*.jsonl")) if src.is_dir() else []
    copied, redactions = [], []
    for f in files:
        rel = f.relative_to(src)
        out = dest / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        data, names = secrets_scan.redact_bytes(f.read_bytes(), redact, os.environ)
        redactions += [{"file": rel.as_posix(), "pattern": n} for n in names]
        out.write_bytes(data)
        copied.append(rel.as_posix())
    if redactions:
        bar = "!" * 78
        lines = [bar, f"SECRET REDACTED from the archived transcript(s) in {dest}:"]
        lines += [f"  {r['file']}: {r['pattern']}" for r in redactions]
        lines += ["the session is kept and recorded with secret_redacted=true", bar]
        print("\n".join(lines), file=sys.stderr)
    found = bool(session_id) and any(Path(c).name == f"{session_id}.jsonl" for c in copied)
    note = None
    if not copied:
        note = f"no transcript jsonl under {src}"
    elif session_id and not found:
        note = f"no {session_id}.jsonl among the transcripts under {src}"
    manifest = {"source": str(src), "files": copied, "session_id": session_id,
                "session_found": found, "note": note, "secret_redacted": bool(redactions),
                "redactions": redactions}
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "transcripts.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


# The child environment is built from an allowlist, never from the operator's whole
# environment (other tokens, keys and secrets stay out). CLAUDE_CONFIG_DIR,
# CLAUDE_CODE_OAUTH_TOKEN, PATH (venv first) and TEMP/TMP (the arm temp, when given) are set here.
ENV_ALLOW = frozenset({
    "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "PATH", "TEMP", "TMP",
    "USERPROFILE", "HOME", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA", "USERNAME",
    "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432", "COMMONPROGRAMFILES",
    "COMMONPROGRAMFILES(X86)", "COMMONPROGRAMW6432", "ALLUSERSPROFILE", "PUBLIC", "PSMODULEPATH",
    "NUMBER_OF_PROCESSORS", "OS", "PYTHONUTF8", "PYTHONIOENCODING", "LANG", "LC_ALL", "TERM",
    # network: proxy and CA settings, passed through only when set (lowercase variants too,
    # since names are compared upper-cased)
    "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "SSL_CERT_FILE", "REQUESTS_CA_BUNDLE",
    "NODE_EXTRA_CA_CERTS"})
ENV_ALLOW_PREFIXES = ("PROCESSOR_",)
EXTRA_ENV_PREFIXES: tuple[str, ...] = ()  # test hook (tests/conftest.py adds FAKE_CLAUDE_)


def build_env(repo: Path, token: str, cfg: Path, venv: Path = ARM_VENV,
              tmp: Path | None = None) -> dict[str, str]:
    prefixes = ENV_ALLOW_PREFIXES + EXTRA_ENV_PREFIXES
    env = {k: v for k, v in os.environ.items()
           if k.upper() in ENV_ALLOW or k.upper().startswith(prefixes)}
    env["CLAUDE_CONFIG_DIR"] = str(cfg)
    env["CLAUDE_CODE_OAUTH_TOKEN"] = token
    env["PATH"] = venv_path_prefix(repo, venv) + os.pathsep + env.get("PATH", "")
    if tmp is not None:
        env.update(TEMP=str(tmp), TMP=str(tmp), TMPDIR=str(tmp))
    return env


def _num(v) -> float | None:
    return None if isinstance(v, bool) or not isinstance(v, (int, float)) else float(v)


def run(prompt: str, cwd: Path, model: str, budget: float, timeout_s: int, log_dir: Path,
        repo: Path = REPO, config_root: Path = CONFIG_ROOT,
        venv: Path = ARM_VENV, transcript_dir: Path | None = None,
        tmp_dir: Path | None = None) -> SessionResult:
    """transcript_dir: archive the session's transcript jsonl into <transcript_dir>/<session-NNN>/
    as soon as the process ends (the config dir is recreated by the next session)."""
    token = os.environ.get("CLSDD_CLAUDE_TOKEN")
    if not token:
        sys.exit("CLSDD_CLAUDE_TOKEN is not set: export a Claude OAuth token for the runs "
                 "(it is passed to the child as CLAUDE_CODE_OAUTH_TOKEN and never written to disk)")
    cfg = _fresh_config_dir(config_root, Path(cwd).name)
    if tmp_dir is not None:
        Path(tmp_dir).mkdir(parents=True, exist_ok=True)
    env = build_env(repo, token, cfg, venv, tmp_dir)
    argv = resolve_claude_cmd() + [a.replace("{model}", model).replace("{budget}", str(budget))
                                   for a in ARGV_TAIL]

    log_dir.mkdir(parents=True, exist_ok=True)
    n = len(list(log_dir.glob("session-*-prompt.txt"))) + 1
    stem = f"session-{n:03d}"

    def redact(s: str) -> str:
        return s.replace(token, "[REDACTED]")

    (log_dir / f"{stem}-prompt.txt").write_text(redact(prompt), encoding="utf-8")
    raw_path = log_dir / f"{stem}-raw.json"
    kwargs: dict = {}
    if _IS_WINDOWS:
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True

    start = time.monotonic()
    proc = subprocess.Popen(argv, cwd=str(cwd), env=env, stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kwargs)
    timed_out = False
    try:
        out, err = proc.communicate(prompt.encode("utf-8"), timeout=timeout_s)
    except subprocess.TimeoutExpired:
        timed_out = True
        _kill_tree(proc)
        try:
            out, err = proc.communicate(timeout=10)
        except (subprocess.TimeoutExpired, OSError):
            out, err = b"", b""
            proc.poll()
    duration = time.monotonic() - start
    stdout = out.decode("utf-8", errors="replace")
    stderr = err.decode("utf-8", errors="replace")
    code = proc.returncode if proc.returncode is not None else -1

    raw: dict | None = None
    try:
        parsed = json.loads(stdout)
        raw = parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        pass
    raw_path.write_text(redact(json.dumps(raw, indent=2) if raw is not None else stdout),
                        encoding="utf-8")

    text = (raw or {}).get("result")
    text = text if isinstance(text, str) else ""
    subtype = str((raw or {}).get("subtype") or "")
    ok = (not timed_out and code == 0 and raw is not None and not raw.get("is_error"))
    if timed_out:
        text = f"timeout after {timeout_s}s (process tree killed)"
    elif raw is None and not text:
        text = f"no JSON from claude (exit {code}): {stderr.strip()[-_STDERR_TAIL:]}"
    # only error channels: stderr, and result text/subtype when the session errored or exited non-zero
    channels = [stderr[-_STDERR_TAIL:]]
    if raw is not None and (raw.get("is_error") or code != 0):
        channels += [text, subtype]
    joined = " ".join(channels)
    config = not ok and not timed_out and bool(CONFIG_RE.search(joined))
    infra = not ok and not timed_out and not config and bool(_INFRA_RE.search(joined))
    turns = (raw or {}).get("num_turns")
    sid = (raw or {}).get("session_id") if isinstance((raw or {}).get("session_id"), str) else None
    manifest = None
    if transcript_dir is not None:
        manifest = archive_transcripts(cfg, Path(transcript_dir) / stem, sid, redact=token)
    result = SessionResult(
        ok=ok, exit_code=code, cost_usd=_num((raw or {}).get("total_cost_usd")),
        duration_s=duration, num_turns=int(turns) if isinstance(turns, int) else None,
        session_id=sid, result_text=text, infra_error=infra, raw_path=raw_path,
        config_error=config, cfg_dir=cfg, transcripts=manifest)
    (log_dir / f"{stem}-session.json").write_text(json.dumps({
        "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        "model": model, "budget_usd": budget, "timeout_s": timeout_s, "cwd": str(cwd),
        "argv": argv, "exit_code": code, "ok": ok, "infra_error": infra, "config_error": config,
        "claude_version": cli_version(), "subtype": subtype,
        "cost_usd": result.cost_usd, "duration_s": round(duration, 2),
        "num_turns": result.num_turns, "session_id": result.session_id,
    }, indent=2), encoding="utf-8")
    return result
