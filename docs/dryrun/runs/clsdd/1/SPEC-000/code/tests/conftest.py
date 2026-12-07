import contextlib
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parent.parent
STARTUP_LIMIT_S = 10.0


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextlib.contextmanager
def running_service(db_path: Path, log_path: Path):
    """Start the service with the contract start command; yield (base_url, seconds_to_healthy)."""
    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"
    cmd = [sys.executable, "-m", "app", "--port", str(port), "--db", str(db_path),
           "--seed", "seed/org.json"]
    with log_path.open("wb") as log:
        proc = subprocess.Popen(cmd, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log,
                                stderr=subprocess.STDOUT)
        try:
            started = time.monotonic()
            deadline = started + STARTUP_LIMIT_S
            while True:
                if proc.poll() is not None:
                    raise RuntimeError(f"service exited early: {log_path.read_text()[-2000:]}")
                try:
                    if httpx.get(base_url + "/health", timeout=1.0, trust_env=False).status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                if time.monotonic() >= deadline:
                    raise RuntimeError(f"service not healthy within {STARTUP_LIMIT_S}s")
                time.sleep(0.1)
            yield base_url, time.monotonic() - started
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


@pytest.fixture(scope="module")
def service(tmp_path_factory):
    workdir = tmp_path_factory.mktemp("service")
    with running_service(workdir / "app.db", workdir / "service.log") as (base_url, elapsed):
        yield {"base_url": base_url, "startup_s": elapsed, "db": workdir / "app.db"}


@pytest.fixture(scope="module")
def client(service):
    with httpx.Client(base_url=service["base_url"], timeout=5.0, trust_env=False) as c:
        yield c
