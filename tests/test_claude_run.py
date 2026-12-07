import json
import os
import sys
from pathlib import Path

import pytest

from harness import claude_run

HERE = Path(__file__).resolve().parent
FAKE = [sys.executable, str(HERE / "fake_claude.py")]
TOKEN = "dummy-token-abc123"


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("CLSDD_CLAUDE_TOKEN", TOKEN)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "leak-me")
    monkeypatch.setenv("CLAUDE_CODE_SOMETHING", "leak-me-too")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "C:/parent/config")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://leak")
    monkeypatch.setenv("HARNESS_CLAUDE_CMD", json.dumps(FAKE))
    monkeypatch.delenv("FAKE_CLAUDE_MODE", raising=False)


def _run(tmp_path, mode="ok", **kw):
    import os
    os.environ["FAKE_CLAUDE_MODE"] = mode
    cwd = tmp_path / "ws"
    cwd.mkdir(exist_ok=True)
    return claude_run.run("hello prompt", cwd, "claude-sonnet-5-5", 5.0, kw.pop("timeout_s", 60),
                          tmp_path / "logs", config_root=tmp_path / "cfg",
                          venv=tmp_path / "armvenv", **kw)


def test_ok_session_recorded(tmp_path):
    r = _run(tmp_path)
    assert r.ok and r.exit_code == 0 and not r.infra_error
    assert r.cost_usd == 0.42 and r.num_turns == 7 and r.session_id == "sess-1"
    assert r.result_text == "done:12"
    assert r.raw_path.is_file() and json.loads(r.raw_path.read_text())["session_id"] == "sess-1"
    logs = list((tmp_path / "logs").iterdir())
    assert any(p.read_text() == "hello prompt" for p in logs if p.name.endswith("prompt.txt"))
    meta = json.loads(next(p for p in logs if p.name.endswith("session.json")).read_text())
    import hashlib
    assert meta["prompt_sha256"] == hashlib.sha256(b"hello prompt").hexdigest()
    assert TOKEN not in "".join(p.read_text() for p in logs)


def test_child_env_is_isolated(tmp_path):
    r = _run(tmp_path)
    d = json.loads(r.raw_path.read_text())["diag"]
    assert not d["has_api_key"] and not d["has_clsdd_token"] and d["oauth_token_present"]
    assert sorted(d["claude_env_keys"]) == ["CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CONFIG_DIR"]
    assert Path(d["config_dir"]) == tmp_path / "cfg" / "ws"
    assert str(claude_run.REPO).lower() not in d["config_dir"].lower()
    assert not d["anthropic_keys"]
    assert d["path0"].endswith(("Scripts", "bin")) and "armvenv" in d["path0"]
    assert str(claude_run.REPO).lower() not in d["path"].lower()
    argv = d["argv"]
    assert "--bare" not in argv
    i = argv.index("--mcp-config")
    assert argv[i + 1] == '{"mcpServers":{}}' and "--strict-mcp-config" in argv
    assert argv[argv.index("--model") + 1] == "claude-sonnet-5-5"
    assert argv[argv.index("--max-budget-usd") + 1] == "5.0"


def test_usage_limit_is_infra(tmp_path):
    r = _run(tmp_path, "usage_limit")
    assert not r.ok and r.infra_error


@pytest.mark.parametrize("mode", ["api_5xx", "auth_fail"])
def test_outage_shapes_are_infra(tmp_path, mode):
    r = _run(tmp_path, mode)
    assert not r.ok and r.infra_error


def test_unsupported_model_is_config_error_not_infra(tmp_path):
    r = _run(tmp_path, "unsupported_model")
    assert not r.ok and r.config_error and not r.infra_error


@pytest.mark.parametrize("text", [
    "API Error: 400 Claude Code 2.1.263 does not support this model; version 2.1.280 or newer is required",
    "unknown model: foo", "The model claude-x was not found", "invalid model"])
def test_config_regex_shapes(text):
    assert claude_run.CONFIG_RE.search(text)


def test_ok_session_prose_is_never_infra(tmp_path):
    r = _run(tmp_path, "ok_prose")
    assert r.ok and not r.infra_error


@pytest.mark.parametrize("text", [
    "Claude usage limit reached", "You've hit your limit", "API Error: 429 too many",
    "API Error: 503", "overloaded_error", "Connection error.", "read ECONNRESET",
    "fetch failed", "HTTP 401", "OAuth token expired", "Authentication failed"])
def test_infra_regex_shapes(text):
    assert claude_run._INFRA_RE.search(text)


def test_infra_session_is_not_config_error(tmp_path):
    assert not _run(tmp_path, "usage_limit").config_error


def test_infra_regex_ignores_budget_and_noise():
    assert not claude_run._INFRA_RE.search("error_max_budget_usd")
    assert not claude_run._INFRA_RE.search("ran 4012 tests")


def test_budget_exhausted_not_infra(tmp_path):
    r = _run(tmp_path, "budget")
    assert not r.ok and not r.infra_error and r.num_turns == 9


def test_timeout_kills_and_is_not_infra(tmp_path):
    r = _run(tmp_path, "sleep", timeout_s=2)
    assert isinstance(r.exit_code, int)
    assert not r.ok and not r.infra_error and "timeout" in r.result_text


def test_missing_token_exits_clearly(tmp_path, monkeypatch):
    monkeypatch.delenv("CLSDD_CLAUDE_TOKEN")
    with pytest.raises(SystemExit) as e:
        _run(tmp_path)
    assert "CLSDD_CLAUDE_TOKEN" in str(e.value)


def test_config_dir_clean(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_NO_TRANSCRIPT", "1")  # the session's own transcript is not stale
    cfg = tmp_path / "cfg" / "ws"
    cfg.mkdir(parents=True, exist_ok=True)
    (cfg / "stale.json").write_text("x")
    _run(tmp_path)
    assert [p.name for p in cfg.iterdir()] == ["settings.json"]
    assert json.loads((cfg / "settings.json").read_text()) == {}


def test_resolve_claude_unwraps_cmd_shim(tmp_path, monkeypatch):
    exe = tmp_path / "node_modules" / "pkg" / "claude.exe"
    exe.parent.mkdir(parents=True)
    exe.write_text("")
    shim = tmp_path / "claude.cmd"
    shim.write_text('@ECHO off\r\n"%dp0%\\node_modules\\pkg\\claude.exe"   %*\r\n')
    monkeypatch.delenv("HARNESS_CLAUDE_CMD")
    monkeypatch.setattr(claude_run.shutil, "which", lambda *_a, **_k: str(shim))
    assert claude_run.resolve_claude_cmd() == [str(exe)]


def test_prompts_render_and_baseline_is_clean():
    for name in ("baseline", "builder", "fix", "referee"):
        assert claude_run.load_prompt(name, "SPEC-002")
    b = claude_run.load_prompt("baseline", "SPEC-002")
    assert "SPEC-002" in b and "<ID>" not in b
    for bad in ("CL-SDD", "cl-sdd", "CLAUDE.md", "verifier", "trace", "AC tag"):
        assert bad.lower() not in b.lower(), bad


def test_arm_venv_constant_outside_repo():
    from harness.env import ARM_VENV
    assert ARM_VENV == Path(r"C:\work-env")
    assert claude_run.REPO not in ARM_VENV.parents
    assert claude_run.build_env.__defaults__[0] == ARM_VENV


def test_env_helpers_target(tmp_path):
    from harness import env as henv
    t = tmp_path / "v"
    pre = henv.venv_path_prefix(claude_run.REPO, t)
    assert Path(pre).parent == t.resolve()
    assert henv.venv_path_prefix(claude_run.REPO).startswith(str(claude_run.REPO.resolve()))


def test_child_env_has_no_repo_path_even_with_pwd(monkeypatch):
    monkeypatch.setenv("PWD", claude_run.REPO.as_posix())
    monkeypatch.setenv("OLDPWD", str(claude_run.REPO))
    e = claude_run.build_env(claude_run.REPO, "t", Path("C:/cfg/x"), Path("C:/armvenv"))
    for v in e.values():
        assert str(claude_run.REPO).lower() not in v.lower()


def test_cli_version_cached_per_process_including_failure(monkeypatch):
    calls = []

    class R:
        returncode, stdout = 1, ""

    def fake_run(cmd, **kw):
        calls.append(cmd)
        return R()
    monkeypatch.setattr(claude_run, "_VERSIONS", {})
    monkeypatch.setenv("HARNESS_CLAUDE_CMD", json.dumps(["no-such-claude"]))
    monkeypatch.setattr(claude_run.subprocess, "run", fake_run)
    assert claude_run.cli_version() is None and claude_run.cli_version() is None
    assert len(calls) == 1, "a failed version read is cached, not retried per session"

    def boom(cmd, **kw):
        calls.append(cmd)
        raise OSError("gone")
    monkeypatch.setattr(claude_run.subprocess, "run", boom)
    monkeypatch.setenv("HARNESS_CLAUDE_CMD", json.dumps(["other-claude"]))
    assert claude_run.cli_version() is None and claude_run.cli_version() is None
    assert len(calls) == 2


def test_transcript_archived_before_next_session(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_TOOLS", json.dumps(
        [["Bash", {"command": "echo " + TOKEN}], ["Read", {"file_path": "app/main.py"}]]))
    r = _run(tmp_path, transcript_dir=tmp_path / "tr")
    m = r.transcripts
    assert m["session_found"] and m["note"] is None and len(m["files"]) == 1
    f = tmp_path / "tr" / "session-001" / m["files"][0]
    assert f.name == "sess-1.jsonl" and "[REDACTED]" in f.read_text() and TOKEN not in f.read_text()
    assert json.loads((tmp_path / "tr" / "session-001" / "transcripts.json").read_text()) == m
    r2 = _run(tmp_path, transcript_dir=tmp_path / "tr")  # recreates the config dir
    assert r2.transcripts["session_found"] and f.is_file(), "first archive survives"
    assert (tmp_path / "tr" / "session-002" / r2.transcripts["files"][0]).is_file()


def test_transcript_missing_is_said_not_guessed(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_NO_TRANSCRIPT", "1")
    r = _run(tmp_path, transcript_dir=tmp_path / "tr")
    assert r.transcripts["files"] == [] and not r.transcripts["session_found"]
    assert "no transcript jsonl" in r.transcripts["note"]


def test_no_archive_without_transcript_dir(tmp_path):
    assert _run(tmp_path).transcripts is None


# ---------------------------------------------------------------- fix round 1 (I3)

def test_child_env_is_an_allowlist(monkeypatch, tmp_path):
    for k in ("GH_TOKEN", "AWS_SECRET_ACCESS_KEY", "OPENAI_API_KEY", "DB_PASSWORD", "NPM_TOKEN",
              "SOME_RANDOM_VAR"):
        monkeypatch.setenv(k, "secret-value-123")
    monkeypatch.setenv("SYSTEMROOT", r"C:\Windows")
    monkeypatch.setenv("PROCESSOR_ARCHITECTURE", "AMD64")
    e = claude_run.build_env(claude_run.REPO, "t", tmp_path / "cfg", tmp_path / "v",
                             tmp=tmp_path / "armtmp")
    assert "secret-value-123" not in "".join(e.values())
    assert e["SYSTEMROOT"] == r"C:\Windows" and e["PROCESSOR_ARCHITECTURE"] == "AMD64"
    assert e["TEMP"] == e["TMP"] == str(tmp_path / "armtmp")
    assert e["CLAUDE_CODE_OAUTH_TOKEN"] == "t" and e["CLAUDE_CONFIG_DIR"] == str(tmp_path / "cfg")
    assert {k.upper() for k in e} <= claude_run.ENV_ALLOW | {"CLAUDE_CODE_OAUTH_TOKEN",
                                                             "CLAUDE_CONFIG_DIR", "TMPDIR"} | {
        k.upper() for k in e if k.upper().startswith(("PROCESSOR_", "FAKE_CLAUDE_"))}


def test_session_gets_arm_temp(tmp_path):
    r = _run(tmp_path, tmp_dir=tmp_path / "armtmp")
    assert r.ok and (tmp_path / "armtmp").is_dir()


@pytest.mark.parametrize("cmd,pattern", [
    ("export GH_TOKEN=ghp_" + "A" * 30, "github-token"),
    ("echo github_pat_" + "B" * 30, "github-pat"),
    ("set MY_API_KEY=abcdef123456", "token-or-key-assignment"),
    ("DB_PASSWORD=hunter2hunter2 python x", "password-assignment"),
    ("AWS_SECRET_ACCESS_KEY=abcdefgh12345678", "secret-assignment"),
    ("echo s" + "k-ant-oat01-xyz", "anthropic-token"),
])
def test_secret_in_transcript_fails_and_keeps_nothing(tmp_path, monkeypatch, cmd, pattern):
    from harness.secrets_scan import SecretFound
    monkeypatch.setenv("FAKE_CLAUDE_TOOLS", json.dumps([["Bash", {"command": cmd}]]))
    with pytest.raises(SecretFound) as e:
        _run(tmp_path, transcript_dir=tmp_path / "tr")
    assert pattern in str(e.value)
    secret = cmd.split("=", 1)[-1].split()[-1]
    assert secret not in str(e.value), "the match is never reported"
    assert not (tmp_path / "tr" / "session-001").exists()


def test_token_prefix_in_transcript_fails(tmp_path, monkeypatch):
    from harness.secrets_scan import SecretFound
    long = "tok" + "x" * 40
    monkeypatch.setenv("CLSDD_CLAUDE_TOKEN", long)
    monkeypatch.setenv("FAKE_CLAUDE_TOOLS", json.dumps([["Bash", {"command": "echo " + long[:25]}]]))
    with pytest.raises(SecretFound, match="harness-token-prefix"):
        _run(tmp_path, transcript_dir=tmp_path / "tr")


def test_scan_secrets_cli(tmp_path, capsys):
    from harness import __main__ as cli
    d = tmp_path / "runs"
    (d / "a").mkdir(parents=True)
    (d / "a" / "t.jsonl").write_text("x github_pat_" + "C" * 30 + "\n")
    (d / "ok.txt").write_text("REFEREE_BASE_URL=http://x CLSDD_CLAUDE_TOKEN=\"$(powershell ...)\"\n")
    assert cli.main(["scan-secrets", str(d)]) == 1
    out = capsys.readouterr().out
    assert "a/t.jsonl: github-pat" in out and "C" * 30 not in out and "ok.txt" not in out
    (d / "a" / "t.jsonl").unlink()
    assert cli.main(["scan-secrets", str(d)]) == 0
    assert cli.main(["scan-secrets", str(tmp_path / "nope")]) == 2
