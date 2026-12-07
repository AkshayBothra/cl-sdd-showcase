"""Shared test setup."""
import pytest


@pytest.fixture(autouse=True)
def _cwd_in_tmp(tmp_path, monkeypatch):
    """Run every test from its own tmp dir. A fake agent or app started without an explicit cwd
    writes into the process cwd; with pytest started from the repo root that was the repo itself
    (an untracked app/__main__.py once appeared there). Tests address repo files by absolute path."""
    monkeypatch.chdir(tmp_path)
