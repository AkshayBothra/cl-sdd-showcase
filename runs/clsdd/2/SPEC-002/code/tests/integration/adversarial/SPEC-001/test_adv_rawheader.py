"""SPEC-001-AC4: raw-socket identity header with surrounding spaces must be 401 (Appendix B.3)."""
import os, socket, sys, subprocess, json, time
import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))


def _status(port, value):
    s = socket.create_connection(("127.0.0.1", port))
    s.sendall(b"GET /expenses HTTP/1.1\r\nHost: x\r\nConnection: close\r\nX-User-Id:" + value + b"\r\n\r\n")
    line = s.recv(200).split(b"\r\n")[0]
    s.close()
    return line


@pytest.fixture(scope="module")
def port(tmp_path_factory):
    d = tmp_path_factory.mktemp("raw")
    (d / "s.json").write_text(json.dumps({"users": [{"id": "u-emp-01"}], "fx_to_usd": {"USD": "1", "EUR": "1.08", "GBP": "1.25", "INR": "0.012"}}))
    t = socket.socket()
    t.bind(("127.0.0.1", 0))
    pt = t.getsockname()[1]
    t.close()
    p = subprocess.Popen([sys.executable, "-m", "app", "--port", str(pt), "--db", str(d / "db"), "--seed", str(d / "s.json")], cwd=ROOT)
    time.sleep(1.5)
    yield pt
    p.kill()


def test_SPEC_001_AC4_control_exact_id_accepted(port):
    assert b" 200 " in _status(port, b" u-emp-01")  # sanity: single space after colon is normal OWS


def test_SPEC_001_AC4_trailing_space(port):
    assert b" 401 " in _status(port, b" u-emp-01 ")


def test_SPEC_001_AC4_leading_extra_space(port):
    """Value ' u-emp-01' (space is part of the value per B.3)."""
    assert b" 401 " in _status(port, b"  u-emp-01")
