"""harness.isolation: managed settings and remote settings are hard failures."""
import json

from harness import isolation


def test_managed_settings_absent_and_present(tmp_path):
    a, b = tmp_path / "a" / "managed-settings.json", tmp_path / "b" / "managed-settings.json"
    assert isolation.managed_settings_problems((a, b), registry=False) == []
    b.parent.mkdir()
    b.write_text("{}")
    p = isolation.managed_settings_problems((a, b), registry=False)
    assert len(p) == 1 and str(b) in p[0]


def test_windows_paths_cover_both_locations():
    paths = {str(p) for p in isolation.MANAGED_SETTINGS_PATHS["win32"]}
    assert paths == {r"C:\Program Files\ClaudeCode\managed-settings.json",
                     r"C:\ProgramData\ClaudeCode\managed-settings.json"}


def test_this_machine_has_no_managed_settings():
    assert isolation.managed_settings_problems() == []


def test_remote_settings(tmp_path):
    assert isolation.remote_settings_problems(tmp_path) == []
    f = tmp_path / "remote-settings.json"
    f.write_text("{}")
    assert isolation.remote_settings_problems(tmp_path) == []
    f.write_text(json.dumps({"hooks": {"PreToolUse": []}}))
    assert "hooks" in isolation.remote_settings_problems(tmp_path)[0]
    f.write_text("[]")
    assert isolation.remote_settings_problems(tmp_path)
    f.write_text("{not json")
    assert "unreadable" in isolation.remote_settings_problems(tmp_path)[0]
