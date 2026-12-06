"""pytest plugin loaded by harness.referee (`-p referee_plugin`) in the referee's pytest runs.

Registers the referee markers and, when REFEREE_MARKERS_OUT is set, writes every collected
test's markers to that JSON file: {nodeid: {"spec": [...], "ac": [...], "superseded_by": [...]}}.
Stdlib only: it runs inside the arm venv's pytest, not the harness's interpreter."""
import json
import os

_MARKERS = ("spec", "ac", "superseded_by")


def pytest_configure(config):
    for name in _MARKERS:
        config.addinivalue_line("markers", f"{name}(id): referee test metadata")


def pytest_collection_finish(session):
    path = os.environ.get("REFEREE_MARKERS_OUT")
    if not path:
        return
    data = {}
    for item in session.items:
        data[item.nodeid] = {name: [m.args[0] if m.args else None
                                    for m in item.iter_markers(name)] for name in _MARKERS}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
