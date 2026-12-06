"""Pinned virtualenv management for the showcase harness."""
import hashlib
import os
import subprocess
import sys
from pathlib import Path

_MARKER = ".requirements.sha256"


def _venv_python(venv: Path) -> Path:
    if os.name == "nt":
        return venv / "Scripts" / "python.exe"
    return venv / "bin" / "python"


def _req_hash(repo: Path) -> str:
    return hashlib.sha256((repo / "skeleton" / "requirements.txt").read_bytes()).hexdigest()


def ensure_venv(repo: Path) -> Path:
    """Create repo/.venv from skeleton/requirements.txt if absent or stale; return its python."""
    repo = Path(repo).resolve()
    venv = repo / ".venv"
    py = _venv_python(venv)
    marker = venv / _MARKER
    want = _req_hash(repo)
    if py.exists() and marker.exists() and marker.read_text().strip() == want:
        return py
    subprocess.run([sys.executable, "-m", "venv", "--clear", str(venv)], check=True)
    subprocess.run([str(py), "-m", "pip", "install", "-q", "-r",
                    str(repo / "skeleton" / "requirements.txt")], check=True)
    marker.write_text(want + "\n")
    return py


def venv_path_prefix(repo: Path) -> str:
    """Directory to prepend to PATH so `python` resolves to the venv."""
    return str(_venv_python(Path(repo).resolve() / ".venv").parent)
