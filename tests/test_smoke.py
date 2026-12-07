"""harness.smoke: the init-event checks (the real session is run by hand, see docs/dryrun)."""
from pathlib import Path

import pytest

from harness import smoke

USER = {"skills": {"powerslide", "deep-research"}, "commands": {"create-architecture-documentation"},
        "agents": {"typescript-pro"}}


def init(**kw):
    base = {"type": "system", "subtype": "init", "claude_code_version": "2.1.263", "tools": ["Read"],
            "mcp_servers": [], "plugins": [], "skills": ["deep-research", "loop"],
            "slash_commands": ["loop", "clear"], "agents": ["Explore"]}
    return {**base, **kw}


def test_clean_init_passes(tmp_path):
    cfg = tmp_path / "cfg"
    ev = init(memory_paths={"auto": str(cfg / "projects" / "x" / "memory")})
    assert smoke.check_init(ev, USER, cfg) == []


def test_contamination_flagged(tmp_path):
    ev = init(plugins=[{"name": "superpowers", "path": "x"}], mcp_servers=[{"name": "gmail"}],
              tools=["Read", "mcp__gmail__send"], skills=["powerslide", "anthropic-skills:pdf"],
              slash_commands=["create-architecture-documentation"], agents=["typescript-pro"],
              memory_paths={"user": str(Path.home() / ".claude" / "CLAUDE.md")})
    p = " | ".join(smoke.check_init(ev, USER, tmp_path / "cfg"))
    for needle in ("plugins loaded", "MCP servers", "MCP tools", "powerslide", "namespaced",
                   "create-architecture-documentation", "typescript-pro", "outside the fresh"):
        assert needle in p, needle


def test_bundled_name_only_exempt_for_verified_version(tmp_path):
    assert smoke.check_init(init(), USER, tmp_path) == []
    p = smoke.check_init(init(claude_code_version="9.9.9"), USER, tmp_path)
    assert any("deep-research" in x for x in p)


def test_argv_is_claude_run_tail_with_stream_json():
    a = smoke.smoke_argv("m", 1.0)
    assert a[a.index("--output-format") + 1] == "stream-json" and a[-1] == "--verbose"
    assert "--strict-mcp-config" in a and '{"mcpServers":{}}' in a


PLUGINS = ["cc-plugin-agents-md", "cc-plugin-telemetry", "cc-plugin-privacy",
           "cc-plugin-plugin-authoring", "cc-plugin-verbs"]


def plug(name, path="builtin", source=None):
    return {"name": name, "path": path, "source": source or f"{name}@builtin"}


@pytest.mark.parametrize("name", PLUGINS)
def test_builtin_plugin_passes_on_2_1_337(tmp_path, name):
    ev = init(claude_code_version="2.1.337", plugins=[plug(name)])
    assert smoke.check_init(ev, USER, tmp_path) == []


def test_all_five_builtin_plugins_pass_together(tmp_path):
    ev = init(claude_code_version="2.1.337", plugins=[plug(n) for n in PLUGINS])
    assert smoke.check_init(ev, USER, tmp_path) == []


@pytest.mark.parametrize("bad", [
    plug("cc-plugin-verbs", path="/home/u/.claude/plugins/x"),
    plug("cc-plugin-verbs", source="cc-plugin-verbs@market"),
    plug("cc-plugin-unknown"),
    plug("superpowers", path="builtin"),
])
def test_non_exempt_plugin_fails_on_2_1_337(tmp_path, bad):
    p = smoke.check_init(init(claude_code_version="2.1.337", plugins=[bad]), USER, tmp_path)
    assert any("plugins loaded" in x for x in p)


@pytest.mark.parametrize("version", ["2.1.263", "2.1.338", "9.9.9"])
def test_builtin_plugin_fails_on_other_versions(tmp_path, version):
    p = smoke.check_init(init(claude_code_version=version, plugins=[plug("cc-plugin-verbs")]),
                         USER, tmp_path)
    assert any("plugins loaded" in x for x in p)


def test_deep_research_pinned_for_2_1_337(tmp_path):
    assert smoke.check_init(init(claude_code_version="2.1.337"), USER, tmp_path) == []
