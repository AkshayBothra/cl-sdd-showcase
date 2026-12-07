import pytest

from charlib import Client, free_port, start


@pytest.fixture
def c(tmp_path):
    """A fresh service on a fresh database for every test."""
    port = free_port()
    proc = start(tmp_path / "t.db", port)
    try:
        yield Client(port)
    finally:
        proc.kill()
        proc.wait()
