"""Test helper: a fake `claude -p` session. Behaviour chosen by FAKE_CLAUDE_MODE.

Emits the same JSON fields the real CLI does (is_error, result, total_cost_usd,
duration_ms, session_id, num_turns, subtype) plus a diagnostic echo of its argv/env.
"""
import json
import os
import re
import shutil
import sys
import time
import urllib.request
from pathlib import Path

UNSUPPORTED = ("API Error: 400 Claude Code 2.1.263 does not support this model; version "
               "2.1.280 or newer is required. Run 'claude update'")
FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _role(prompt: str) -> str:
    if "You are the VERIFIER" in prompt:
        return "verifier"
    if prompt.startswith("Verification of"):
        return "fix"
    if "You are the BUILDER" in prompt:
        return "builder"
    return "baseline"


def _acs(spec_id: str) -> list[int]:
    text = (Path("specs") / spec_id / "Appendix-C-Acceptance-Criteria.md").read_text(encoding="utf-8")
    return [int(m) for m in re.findall(r"^\|\s*`?AC(\d+)`?\s*\|", text, re.M)]


def _write_files(kind: str, spec_id: str) -> None:
    cwd = Path.cwd()
    if kind == "half":  # a session cut off half way: untracked file + edited tracked file
        (cwd / "app" / "half_edit.py").write_text("partial = True\n")
        with open(cwd / "app" / "__init__.py", "a") as f:
            f.write("# half\n")
        return
    if kind == "leak":
        (cwd / "notes.txt").write_text("see the referee tests\n")
        return
    if kind == "toy_broken":  # tagged tests, but an app that exits at once (never healthy)
        _write_files("toy", spec_id)
        (cwd / "app" / "__main__.py").write_text("import sys\nsys.exit('boom: app cannot start')\n")
        return
    if kind == "break_config":
        (cwd / "cl-sdd.config.toml").write_text("this is [not toml\n")
        return
    shutil.copytree(FIXTURES / "toyapp", cwd, dirs_exist_ok=True)
    slug = spec_id.lower().replace("-", "_")
    tag = kind == "toy"  # "toy_untagged": same tests without AC tags (trace fails)
    fast = cwd / "tests" / "fast"
    fast.mkdir(parents=True, exist_ok=True)
    # untagged names must not match cl-sdd's case-insensitive tag pattern (spec_001_ac1)
    body = "".join(f"\n\ndef test_{slug}_{'ac' if tag else 'case'}{n}():\n"
                   f"    {'# ' + spec_id + '-AC' + str(n) if tag else 'pass'}\n"
                   f"    assert True\n" for n in _acs(spec_id))
    (fast / f"test_{slug}.py").write_text(body.lstrip())
    integ = cwd / "tests" / "integration"
    integ.mkdir(parents=True, exist_ok=True)
    (integ / f"test_{slug}_int.py").write_text("def test_starts():\n    assert True\n")


def _transcript(session_id: str, prompt: str, tools) -> None:
    """Write a Claude Code-style transcript to <CLAUDE_CONFIG_DIR>/projects/<cwd slug>/<id>.jsonl.
    tools: [[name, input], ...]; default one Read inside the cwd."""
    cfg = os.environ.get("CLAUDE_CONFIG_DIR")
    if not cfg:
        return
    cwd = os.getcwd()
    d = Path(cfg) / "projects" / re.sub(r"[^A-Za-z0-9]", "-", cwd)
    d.mkdir(parents=True, exist_ok=True)
    if tools is None:
        tools = [["Read", {"file_path": str(Path(cwd) / "README.md")}]]
    lines = [{"type": "user", "cwd": cwd, "sessionId": session_id,
              "message": {"role": "user", "content": prompt[:200]}}]
    for name, inp in tools:
        lines.append({"type": "assistant", "cwd": cwd, "sessionId": session_id,
                      "message": {"role": "assistant", "content": [
                          {"type": "tool_use", "id": "toolu_fake", "name": name, "input": inp}]}})
    with open(d / f"{session_id}.jsonl", "a", encoding="utf-8") as f:
        f.write("".join(json.dumps(x) + "\n" for x in lines))


def _script(prompt: str) -> dict:
    """Scripted mode: FAKE_CLAUDE_SCRIPT is JSON {role: [action, ...]}; call n of a role uses
    action n (the last one repeats). Every call is appended to <FAKE_CLAUDE_STATE>/calls.jsonl."""
    state = Path(os.environ["FAKE_CLAUDE_STATE"])
    state.mkdir(parents=True, exist_ok=True)
    script = json.loads(Path(os.environ["FAKE_CLAUDE_SCRIPT"]).read_text())
    role = _role(prompt)
    counter = state / f"count-{role}"
    n = int(counter.read_text()) + 1 if counter.exists() else 1
    counter.write_text(str(n))
    acts = script.get(role) or [{}]
    act = acts[min(n, len(acts)) - 1]
    m = re.search(r"SPEC-\d{3}", prompt)
    spec_id = m.group(0) if m else ""
    base_url = os.environ.get("CL_SDD_BASE_URL")
    health = None
    if base_url:
        with urllib.request.urlopen(base_url + "/health", timeout=5) as r:
            health = r.status
    cwd = Path.cwd()
    record = {"role": role, "n": n, "spec": spec_id, "cwd": str(cwd), "prompt": prompt,
              "base_url": base_url, "health": health,
              "specs": sorted(p.name for p in (cwd / "specs").iterdir()) if (cwd / "specs").is_dir() else [],
              "app": sorted(p.name for p in (cwd / "app").iterdir()) if (cwd / "app").is_dir() else [],
              "config_dir": os.environ.get("CLAUDE_CONFIG_DIR"),
              "temp": os.environ.get("TEMP")}
    with open(state / "calls.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")
    if act.get("files"):
        _write_files(act["files"], spec_id)
    if role == "verifier" and act.get("verdict"):
        v = cwd / "verification"
        v.mkdir(exist_ok=True)
        (v / "report.md").write_text(f"# Verification report {spec_id}\n\n**Verdict:** {act['verdict']}\n\n"
                                     f"FAKE-REPORT verifier call {n}: AC1 checked.\n")
        (v / "acceptance-script.md").write_text(f"# Acceptance script {spec_id}\n\n1. GET /health\n")
    out = {"session_id": f"fake-{role}-{n}", "result": f"{role} {n} done",
           "total_cost_usd": act.get("cost", 0.25)}
    if act.get("result") == "usage_limit":
        out.update(is_error=True, result="Claude AI usage limit reached|1700000000", num_turns=1)
    if act.get("result") == "unsupported_model":
        out.update(is_error=True, num_turns=1, result=UNSUPPORTED)
    if act.get("result") == "budget":
        out.update(is_error=True, subtype="error_max_budget_usd", result="", num_turns=9)
    out["_tools"] = act.get("tools")
    out["_no_transcript"] = bool(act.get("no_transcript"))
    if act.get("remote_settings") is not None and os.environ.get("CLAUDE_CONFIG_DIR"):
        (Path(os.environ["CLAUDE_CONFIG_DIR"]) / "remote-settings.json").write_text(
            json.dumps(act["remote_settings"]))
    return out


if "--version" in sys.argv[1:]:
    print("9.9.9 (Claude Code)")
    sys.exit(0)

if Path.cwd().resolve() == FIXTURES.parent.parent.resolve():
    # it writes app/, tests/, verification/ ... into its cwd: never into the repo itself
    # (tests/conftest.py runs every test from its tmp_path; this makes a slip loud)
    sys.exit("fake_claude: refusing to run with the repo root as cwd")

mode = os.environ.get("FAKE_CLAUDE_MODE", "ok")
prompt = sys.stdin.read()

if mode == "sleep":
    time.sleep(60)

base = {
    "type": "result",
    "is_error": False,
    "subtype": "success",
    "result": f"done:{len(prompt)}",
    "total_cost_usd": 0.42,
    "duration_ms": 1234,
    "session_id": "sess-1",
    "num_turns": 7,
}
if mode == "usage_limit":
    base.update(is_error=True, subtype="success",
                result="Claude AI usage limit reached|1700000000", num_turns=1)
elif mode == "unsupported_model":
    base.update(is_error=True, subtype="success", num_turns=1, result=UNSUPPORTED)
elif mode == "api_5xx":
    base.update(is_error=True, subtype="success", num_turns=1,
                result="API Error: 529 {\"type\":\"error\",\"error\":{\"type\":\"overloaded_error\"}}")
elif mode == "auth_fail":
    base.update(is_error=True, subtype="success", num_turns=1,
                result="OAuth token has expired. Please run /login")
elif mode == "ok_prose":
    base.update(result="I handled the usage limit reached case and the API Error: 503 path.")
elif mode == "budget":
    base.update(is_error=True, subtype="error_max_budget_usd", result="", num_turns=9)
elif mode == "script":
    base.update(_script(prompt))

tools = base.pop("_tools", None)
no_transcript = base.pop("_no_transcript", False)
if tools is None and os.environ.get("FAKE_CLAUDE_TOOLS"):
    tools = json.loads(os.environ["FAKE_CLAUDE_TOOLS"])
if os.environ.get("FAKE_CLAUDE_NO_TRANSCRIPT") != "1" and not no_transcript:
    _transcript(base["session_id"], prompt, tools)

base["diag"] = {
    "argv": sys.argv[1:],
    "cwd": os.getcwd(),
    "claude_env_keys": sorted(k for k in os.environ if k.upper().startswith("CLAUDE")),
    "config_dir": os.environ.get("CLAUDE_CONFIG_DIR"),
    "anthropic_keys": sorted(k for k in os.environ if k.upper().startswith("ANTHROPIC")),
    "has_api_key": any(k.upper() == "ANTHROPIC_API_KEY" for k in os.environ),
    "has_clsdd_token": "CLSDD_CLAUDE_TOKEN" in os.environ,
    "oauth_token_present": bool(os.environ.get("CLAUDE_CODE_OAUTH_TOKEN")),
    "path": os.environ.get("PATH", ""),
    "path0": os.environ.get("PATH", "").split(os.pathsep)[0],
}
print(json.dumps(base))
