"""harness.serve: serve and gate4 against a stdlib toy app; tmp dirs only."""
import json
import sys
import urllib.request
from pathlib import Path

from harness import referee, serve

from test_restart import TOY

PY = Path(sys.executable)
SEED = referee.REPO / "skeleton" / "seed" / "org.json"


def make_snapshot(runs, run=1, spec="SPEC-001", app_src=None):
    sd = runs / "clsdd" / str(run) / spec
    (sd / "code" / "app").mkdir(parents=True)
    (sd / "code" / "app" / "__init__.py").write_text("")
    (sd / "code" / "app" / "__main__.py").write_text(app_src or TOY.format(mode="persist"))
    for c in (1, 2):
        v = sd / "cycles" / str(c) / "verification"
        v.mkdir(parents=True)
        (v / "acceptance-script.md").write_text("script")
    (sd / "final.json").write_text(json.dumps({"final_verdict": "Pass", "passed": True}))
    return sd


def snap_state(d):
    return {str(p.relative_to(d)): p.read_bytes() for p in sorted(d.rglob("*")) if p.is_file()}


def test_serve_prints_url_and_leaves_snapshot_unchanged(tmp_path):
    runs, wtmp = tmp_path / "runs", tmp_path / "wtmp"
    wtmp.mkdir()
    sd = make_snapshot(runs)
    before = snap_state(sd)
    lines, seen = [], {}

    def wait():
        base = next(l for l in lines if l.startswith("Serving")).split(" at ")[1]
        with urllib.request.urlopen(base + "/health", timeout=5) as r:
            seen["health"] = r.status

    rc = serve.serve(runs, "clsdd", 1, "SPEC-001", python=PY, seed=SEED, tmp_root=wtmp,
                     health_timeout=20, wait=wait, out=lines.append)
    text = "\n".join(lines)
    assert rc == 0 and seen["health"] == 200
    assert "http://127.0.0.1:" in text
    assert str(sd / "cycles" / "2" / "verification" / "acceptance-script.md") in text
    assert "X-User-Id" in text and "u-mgr-eng" in text and "5000.00" in text
    assert snap_state(sd) == before
    assert not any(wtmp.iterdir()), "temp dir removed"


def test_health_timeout_is_nonzero(tmp_path):
    runs, wtmp = tmp_path / "runs", tmp_path / "wtmp"
    wtmp.mkdir()
    make_snapshot(runs, app_src="import sys\nprint('boom', file=sys.stderr)\nraise SystemExit(3)\n")
    lines = []
    rc = serve.serve(runs, "clsdd", 1, "SPEC-001", python=PY, seed=SEED, tmp_root=wtmp,
                     health_timeout=5, wait=lambda: None, out=lines.append)
    assert rc != 0 and "boom" in "\n".join(lines)
    assert not any(wtmp.iterdir())


def test_gate4_lists_nine_and_never_overwrites(tmp_path):
    runs, data = tmp_path / "runs", tmp_path / "data"
    for r in (1, 2, 3):
        for s in serve.GATE4_SPECS:
            make_snapshot(runs, r, s)
    data.mkdir()
    (data / "acceptance.csv").write_text("keep me\n")
    lines = []
    assert serve.gate4(runs, data, out=lines.append) == 0
    text = "\n".join(lines)
    assert text.count("serve:  python -m harness serve --arm clsdd") == 9
    assert "] 3. CL-SDD run 1 SPEC-004" in text and "run 1 SPEC-003" not in text
    assert text.count("final_verdict=Pass passed=True") == 9
    assert (data / "acceptance.csv").read_text() == "keep me\n"
    assert (data / "human-time.csv").read_text() == "date,task,spec,run,minutes\n"


def test_interrupt_stops_app_and_cleans_up(tmp_path):
    import socket
    runs, wtmp = tmp_path / "runs", tmp_path / "wtmp"
    wtmp.mkdir()
    make_snapshot(runs)
    lines = []

    def wait():
        raise KeyboardInterrupt

    port = referee._free_port()
    rc = serve.serve(runs, "clsdd", 1, "SPEC-001", port=port, python=PY, seed=SEED,
                     tmp_root=wtmp, health_timeout=20, wait=wait, out=lines.append)
    assert rc == 0 and any("Serving" in l for l in lines)
    assert not any(wtmp.iterdir())
    with socket.socket() as s:
        s.settimeout(0.5)
        assert s.connect_ex(("127.0.0.1", port)) != 0, "app port is free"


def test_snapshot_seed_ignored_with_warning_and_gate4_runs_flag(tmp_path):
    runs, wtmp = tmp_path / "runs", tmp_path / "wtmp"
    wtmp.mkdir()
    sd = make_snapshot(runs)
    (sd / "code" / "seed").mkdir()
    (sd / "code" / "seed" / "org.json").write_text('{"users": []}')
    lines = []
    serve.serve(runs, "clsdd", 1, "SPEC-001", python=PY, tmp_root=wtmp, health_timeout=20,
                wait=lambda: None, out=lines.append)
    text = "\n".join(lines)
    assert "warning: ignoring" in text and "u-mgr-eng" in text
    assert f"Seed in use: {referee.REPO / 'skeleton' / 'seed' / 'org.json'}" in text
    assert "--runs" in serve.serve_command(runs, "clsdd", 1, "SPEC-001")
    assert "--runs" not in serve.serve_command(referee.REPO / "runs", "clsdd", 1, "SPEC-001")


def test_gate4_prints_human_time_vocabulary(tmp_path):
    lines = []
    serve.gate4(tmp_path / "runs", tmp_path / "data", out=lines.append)
    text = "\n".join(lines)
    for task in ("gate1", "gate4", "adjudication", "referee-review", "report-review", "other"):
        assert task in text
    assert "case" in text.lower() and "minutes" in text
