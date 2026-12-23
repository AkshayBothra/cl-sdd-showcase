"""Shared test setup."""
import os
from pathlib import Path

import pytest

# Tests that need the framework repo's v1.4 tooling (tools/cl_sdd), which is
# not part of this repo and not on framework main yet. Without a checkout
# (e.g. CI, which only clones this repo) they cannot pass: the harness
# defaults CLSDD_REPO to a local Windows path that does not exist there.
# Skip them honestly, like test_specs.py, instead of failing CI.
_FRAMEWORK_TEST_FILES = {"test_analyze.py", "test_arms.py",
                         "test_preconditions.py", "test_workspace.py"}
_CLSDD_REPO = Path(os.environ.get("CLSDD_REPO", r"C:\Workspaces\CD-SDD"))


def pytest_collection_modifyitems(items):
    if (_CLSDD_REPO / "tools" / "cl_sdd").is_dir():
        return
    skip = pytest.mark.skip(
        reason="cl_sdd tooling (framework v1.4) not available; "
               "set CLSDD_REPO to a checkout containing tools/cl_sdd")
    for item in items:
        if Path(str(item.fspath)).name in _FRAMEWORK_TEST_FILES:
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def _cwd_in_tmp(tmp_path, monkeypatch):
    """Run every test from its own tmp dir. A fake agent or app started without an explicit cwd
    writes into the process cwd; with pytest started from the repo root that was the repo itself
    (an untracked app/__main__.py once appeared there). Tests address repo files by absolute path."""
    monkeypatch.chdir(tmp_path)


@pytest.fixture(autouse=True)
def _fake_env_passes(monkeypatch):
    """The child env is an allowlist; let the fake agent's FAKE_CLAUDE_* settings through."""
    from harness import claude_run
    monkeypatch.setattr(claude_run, "EXTRA_ENV_PREFIXES", ("FAKE_CLAUDE_",))
