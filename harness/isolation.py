"""Machine- and config-level isolation checks (the "no hooks or user config" constraint).

Any hit is a hard failure: a managed-settings.json (enterprise policy: it can carry hooks,
permissions and env that every session would load) at a path Claude Code reads, or an isolated
config dir whose remote-settings.json is anything other than `{}`.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# Where Claude Code reads machine-wide managed settings. Windows: the documented
# C:\Program Files\ClaudeCode path, plus C:\ProgramData\ClaudeCode (older CLI versions).
MANAGED_SETTINGS_PATHS = {
    "win32": (Path(r"C:\Program Files\ClaudeCode\managed-settings.json"),
              Path(r"C:\ProgramData\ClaudeCode\managed-settings.json")),
    "darwin": (Path("/Library/Application Support/ClaudeCode/managed-settings.json"),),
    "linux": (Path("/etc/claude-code/managed-settings.json"),),
}
# Windows policy keys newer CLI versions also read; an existing key is treated like the file.
MANAGED_REGISTRY_KEYS = (("HKEY_LOCAL_MACHINE", r"SOFTWARE\Policies\ClaudeCode"),
                         ("HKEY_CURRENT_USER", r"SOFTWARE\Policies\ClaudeCode"))


def managed_settings_paths() -> tuple[Path, ...]:
    return MANAGED_SETTINGS_PATHS.get(sys.platform, MANAGED_SETTINGS_PATHS["linux"])


def _registry_hits() -> list[str]:
    if os.name != "nt":
        return []
    import winreg
    hits = []
    for hive, key in MANAGED_REGISTRY_KEYS:
        try:
            winreg.CloseKey(winreg.OpenKey(getattr(winreg, hive), key))
        except OSError:
            continue
        hits.append(f"{hive}\\{key}")
    return hits


def managed_settings_problems(paths: tuple[Path, ...] | None = None,
                              registry: bool = True) -> list[str]:
    """One problem per managed-settings file (or policy registry key) that exists."""
    problems = [f"machine managed settings present: {p}" for p in
                (managed_settings_paths() if paths is None else paths) if Path(p).exists()]
    if registry:
        problems += [f"machine managed-settings policy key present: {k}" for k in _registry_hits()]
    return problems


def remote_settings_problems(cfg: Path) -> list[str]:
    """The isolated config dir's remote-settings.json must be absent or exactly `{}`."""
    f = Path(cfg) / "remote-settings.json"
    if not f.exists():
        return []
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return [f"{f} is unreadable ({e}); expected {{}} or absent"]
    if data != {}:
        keys = sorted(data) if isinstance(data, dict) else type(data).__name__
        return [f"{f} is not {{}} (keys: {keys}): account remote settings reach the session"]
    return []
