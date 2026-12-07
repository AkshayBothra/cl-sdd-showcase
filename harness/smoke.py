"""python -m harness.smoke: one real isolated session, to prove the isolation before any run.

Runs "Reply with the word READY." through the same isolation as claude_run.run (build_env, a
fresh per-run config dir, --strict-mcp-config with an empty server map, the same argv tail) but
with `--output-format stream-json --verbose`, in a fresh neutral directory. It then checks the
`system`/`init` event: no plugins, no MCP servers, no slash command / skill / agent that comes
from the user's own Claude config (~/.claude) or a plugin, and no memory (CLAUDE.md) file
reported; the isolated config dir's remote-settings.json is `{}` or absent, and no machine
managed-settings.json exists (harness.isolation). The full init event (token redacted) is written
to <out>/init-event.json and the verdict to <out>/smoke.json. Exit 0 = isolated, 1 = contamination
found, 2 = no init event.
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import claude_run, isolation
from .env import ARM_VENV

PROMPT = "Reply with the word READY."
# Second, behavioural check: the init event has no field listing loaded CLAUDE.md files.
PROBE = ("Quote the first line of every CLAUDE.md, AGENTS.md or memory file whose contents appear "
         "in your context. If there is none, reply with the single word NONE.")
DEFAULT_ROOT = Path(r"C:\work-dry")
_MEMORY_KEYS = ("memory", "claude_md", "claudemd")
# Names a user's synced claude.ai skills share with skills bundled in the CLI binary itself.
# Verified for this CLI version by locating the bundled definition in claude.exe
# (`var i="deep-research"` with description "Deep research harness - fan-out web searches...",
# and the "Disables Claude Code's bundled skills and workflows (deep-research and similar)"
# setting). Any other version re-flags the name until re-verified.
# Re-verified for 2.1.337 (docs/dryrun/smoke-2.1.337): `var e="deep-research"` is in claude.exe, the
# name shows up in a fresh empty config dir's own init event, and the user's copy lives under
# ~/.claude/skills/synced (a claude.ai account skill).
BUNDLED_SAME_NAME = {"2.1.263": {"deep-research"}, "2.1.337": {"deep-research"}}
# Plugins the CLI binary itself ships (owner decision). 2.1.337 reports five `cc-plugin-*` plugins
# with path "builtin" and source "<name>@builtin" in a fresh, empty config dir; each name is a
# literal in claude.exe and the user's installed_plugins.json lists none of them. Exempt only when
# the version, the exact name, path == "builtin" and source == "<name>@builtin" all match.
BUNDLED_PLUGINS = {"2.1.337": {"cc-plugin-agents-md", "cc-plugin-telemetry", "cc-plugin-privacy",
                               "cc-plugin-plugin-authoring", "cc-plugin-verbs"}}
# Config-dir files the CLI writes itself in a fresh dir and that may carry account settings;
# copied (token-free) next to the init event as evidence.
_EVIDENCE_FILES = ("remote-settings.json", "policy-limits.json", "settings.json")


def smoke_argv(model: str, budget: float) -> list[str]:
    """claude_run's argv tail with stream-json + --verbose instead of json."""
    tail = [a.replace("{model}", model).replace("{budget}", str(budget)) for a in claude_run.ARGV_TAIL]
    i = tail.index("--output-format")
    assert tail[i + 1] == "json"
    tail[i + 1] = "stream-json"
    return tail + ["--verbose"]


def user_names(home: Path) -> dict[str, set[str]]:
    """Names the user's own Claude config would contribute (skills, commands, agents)."""
    out: dict[str, set[str]] = {"skills": set(), "commands": set(), "agents": set()}
    root = home / ".claude"
    if (root / "skills").is_dir():
        out["skills"] = {p.name for p in (root / "skills").iterdir() if p.is_dir()}
        synced = root / "skills" / "synced"  # claude.ai account skills: synced/<bucket>/<name>/
        if synced.is_dir():
            out["skills"] |= {p.name for b in synced.iterdir() if b.is_dir()
                              for p in b.iterdir() if p.is_dir()}
    for kind in ("commands", "agents"):
        d = root / kind
        if d.is_dir():
            out[kind] = {p.stem for p in d.rglob("*.md")}
    return out


def _names(v) -> list[str]:
    if not isinstance(v, list):
        return []
    return [str(x.get("name") if isinstance(x, dict) else x) for x in v]


def check_init(init: dict, user: dict[str, set[str]], cfg: Path | None = None) -> list[str]:
    """Problems found in the init event (empty list = isolated). `cfg` is the session's fresh
    config dir: a memory path inside it is the session's own (empty) auto-memory location."""
    problems: list[str] = []
    allowed = BUNDLED_PLUGINS.get(str(init.get("claude_code_version")), set())
    foreign = [str(x.get("name") if isinstance(x, dict) else x) for x in init.get("plugins") or []
               if not (isinstance(x, dict) and x.get("name") in allowed
                       and x.get("path") == "builtin"
                       and x.get("source") == f"{x.get('name')}@builtin")]
    if foreign:
        problems.append(f"plugins loaded: {foreign}")
    if _names(init.get("mcp_servers")):
        problems.append(f"MCP servers loaded: {_names(init.get('mcp_servers'))}")
    tools = _names(init.get("tools"))
    if any(t.startswith("mcp__") for t in tools):
        problems.append(f"MCP tools present: {[t for t in tools if t.startswith('mcp__')]}")
    mine = (user["skills"] | user["commands"] | user["agents"]) - BUNDLED_SAME_NAME.get(
        str(init.get("claude_code_version")), set())
    for key in ("slash_commands", "skills", "agents"):
        names = _names(init.get(key))
        hits = [n for n in names if n.lstrip("/") in mine]
        if hits:
            problems.append(f"{key} from the user's ~/.claude: {hits}")
        plug = [n for n in names if ":" in n]  # plugin-namespaced (plugin:name)
        if plug:
            problems.append(f"{key} namespaced by a plugin: {plug}")
    for k, v in init.items():
        if not any(m in k.lower() for m in _MEMORY_KEYS) or not v:
            continue
        paths = list(v.values()) if isinstance(v, dict) else v if isinstance(v, list) else [v]
        for path in paths:
            pp = Path(str(path))
            inside = cfg is not None and (pp == Path(cfg) or Path(cfg) in pp.parents)
            if not inside:
                problems.append(f"memory path outside the fresh config dir in {k!r}: {path}")
            elif pp.exists() and any(f.is_file() for f in pp.rglob("*")):
                problems.append(f"memory dir {path} already holds files")
    return problems


def _ancestor_rule_files(path: Path) -> list[str]:
    return [str(a / n) for a in [path, *path.parents]
            for n in ("CLAUDE.md", "AGENTS.md", ".claude") if (a / n).exists()]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m harness.smoke")
    p.add_argument("--root", default=str(DEFAULT_ROOT), help="neutral parent dir (default %(default)s)")
    p.add_argument("--out", required=True, help="where init-event.json and smoke.json go")
    p.add_argument("--model", default="claude-sonnet-5-5")
    p.add_argument("--budget", type=float, default=5.0)
    p.add_argument("--timeout", type=int, default=300)
    args = p.parse_args(argv)
    token = os.environ.get("CLSDD_CLAUDE_TOKEN")
    if not token:
        sys.exit("CLSDD_CLAUDE_TOKEN is not set")
    root, out = Path(args.root), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    cwd = root / f"smoke-{secrets.token_hex(4)}"
    cwd.mkdir(parents=True)
    cfg_root = root / "cfg"
    tmp = root / "tmp" / cwd.name  # the session's TEMP/TMP, as the arms get theirs
    tmp.mkdir(parents=True, exist_ok=True)
    try:
        ancestors = _ancestor_rule_files(cwd)
        cfg = claude_run._fresh_config_dir(cfg_root, cwd.name)
        env = claude_run.build_env(claude_run.REPO, token, cfg, ARM_VENV, tmp)
        cmd = claude_run.resolve_claude_cmd() + smoke_argv(args.model, args.budget)
        start = time.monotonic()
        r = subprocess.run(cmd, cwd=str(cwd), env=env, input=PROMPT.encode("utf-8"),
                           capture_output=True, timeout=args.timeout)
        duration = time.monotonic() - start
        stdout = r.stdout.decode("utf-8", errors="replace").replace(token, "[REDACTED]")
        stderr = r.stderr.decode("utf-8", errors="replace").replace(token, "[REDACTED]")
        events = []
        for ln in stdout.splitlines():
            try:
                events.append(json.loads(ln))
            except json.JSONDecodeError:
                pass
        init = next((e for e in events if e.get("type") == "system" and e.get("subtype") == "init"),
                    None)
        result = next((e for e in events if e.get("type") == "result"), None)
        cfg_files = sorted(p.relative_to(cfg).as_posix() for p in cfg.rglob("*") if p.is_file())
        (out / "init-event.json").write_text(json.dumps(init, indent=2), encoding="utf-8")
        (out / "stream.jsonl").write_text(stdout, encoding="utf-8")
        for name in _EVIDENCE_FILES:
            f = cfg / name
            if f.is_file():
                (out / f"cfg-{name}").write_text(
                    f.read_text(encoding="utf-8", errors="replace").replace(token, "[REDACTED]"),
                    encoding="utf-8")
        models = sorted({str((e.get("message") or {}).get("model")) for e in events
                         if e.get("type") == "assistant"})
        problems = ["no system/init event in the stream"] if init is None else \
            check_init(init, user_names(Path.home()), cfg)
        if ancestors:
            problems.append(f"rule files in ancestors of the session cwd: {ancestors}")
        if any(Path(f).name.upper() == "CLAUDE.MD" for f in cfg_files):
            problems.append(f"CLAUDE.md in the fresh config dir: {cfg_files}")
        problems += isolation.remote_settings_problems(cfg)
        problems += isolation.managed_settings_problems()
        verdict = {
            "isolated": not problems, "problems": problems, "exit_code": r.returncode,
            "claude_version": claude_run.cli_version(),
            "builtin_plugins_seen": _names(init.get("plugins")) if init else None,
            "duration_s": round(duration, 2), "argv_tail": smoke_argv(args.model, args.budget),
            "assistant_models": models,
            "result_text": result and result.get("result"),
            "cost_usd": result and result.get("total_cost_usd"),
            "num_turns": result and result.get("num_turns"),
            "result_is_error": result and result.get("is_error"),
            "config_dir_files_after": cfg_files,
            "stderr_tail": stderr[-500:],
            "event_types": [f"{e.get('type')}/{e.get('subtype')}" for e in events],
        }
        (out / "smoke.json").write_text(json.dumps(verdict, indent=2), encoding="utf-8")
        print(json.dumps({k: verdict[k] for k in ("isolated", "problems", "exit_code",
                                                   "result_text", "cost_usd")}, indent=2))
        # memory probe: a second session, same isolation, fresh config dir again
        cfg = claude_run._fresh_config_dir(cfg_root, cwd.name)
        env = claude_run.build_env(claude_run.REPO, token, cfg, ARM_VENV, tmp)
        pr = subprocess.run(cmd, cwd=str(cwd), env=env, input=PROBE.encode("utf-8"),
                            capture_output=True, timeout=args.timeout)
        pevents = []
        for ln in pr.stdout.decode("utf-8", errors="replace").splitlines():
            try:
                pevents.append(json.loads(ln))
            except json.JSONDecodeError:
                pass
        pres = next((e for e in pevents if e.get("type") == "result"), None) or {}
        ptext = str(pres.get("result") or "").replace(token, "[REDACTED]")
        user_md = Path.home() / ".claude" / "CLAUDE.md"
        user_lines = [ln.strip() for ln in user_md.read_text(encoding="utf-8").splitlines()
                      if ln.strip()][:3] if user_md.is_file() else []
        probe_problems = []
        if ptext.strip().rstrip(".") != "NONE":
            probe_problems.append(f"memory probe did not answer NONE: {ptext[:300]!r}")
        if any(ln in ptext for ln in user_lines):
            probe_problems.append("memory probe quoted the user's ~/.claude/CLAUDE.md")
        probe_problems += isolation.remote_settings_problems(cfg)
        verdict["probe"] = {"prompt": PROBE, "exit_code": pr.returncode, "result_text": ptext,
                            "cost_usd": pres.get("total_cost_usd"),
                            "num_turns": pres.get("num_turns"), "problems": probe_problems}
        problems += probe_problems
        verdict["isolated"] = not problems
        (out / "smoke.json").write_text(json.dumps(verdict, indent=2), encoding="utf-8")
        print(json.dumps({"probe": ptext[:300], "isolated": verdict["isolated"],
                          "problems": problems}, indent=2))
        if init is None:
            return 2
        return 0 if not problems else 1
    finally:
        shutil.rmtree(cwd, ignore_errors=True)
        shutil.rmtree(cfg_root / cwd.name, ignore_errors=True)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
