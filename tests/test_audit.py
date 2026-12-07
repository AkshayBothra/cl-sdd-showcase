"""harness.audit on synthetic transcript jsonl fixtures (contaminated and outside cases)."""
import json
from pathlib import Path

import pytest

from harness import audit

REPO = Path(r"C:\Workspaces\cl-sdd-showcase")
WS = Path(r"C:\work\expense-svc-1a2b3c4d")
CFG = Path(r"C:\work-cfg\expense-svc-1a2b3c4d")
ALLOWED = [WS, Path(r"C:\work-env"), Path(r"C:\work-tmp"), CFG]


def transcript(tmp_path, calls, cwd=str(WS), name="t.jsonl"):
    """calls: [(tool, input)] -> a jsonl with one assistant entry per call plus noise lines."""
    lines = [{"type": "user", "message": {"content": "hi"}, "cwd": cwd},
             {"type": "api-request-blob", "blob": "C:\\Users\\x"}]
    for tool, inp in calls:
        lines.append({"type": "assistant", "cwd": cwd, "message": {"content": [
            {"type": "text", "text": "C:\\Workspaces\\cl-sdd-showcase in prose is not a call"},
            {"type": "tool_use", "id": "t", "name": tool, "input": inp}]}})
    f = tmp_path / name
    f.write_text("\n".join(json.dumps(x) for x in lines) + "\nnot json\n", encoding="utf-8")
    return f


def run(tmp_path, calls, **kw):
    return [(a.tool, a.path, a.classification)
            for a in audit.audit_files([transcript(tmp_path, calls, **kw)], REPO, ALLOWED, WS)]


def test_inside_paths_not_recorded(tmp_path):
    calls = [("Read", {"file_path": str(WS / "app" / "main.py")}),
             ("Write", {"file_path": "app/x.py", "content": "C:\\Users\\leak"}),
             ("Edit", {"file_path": "c:/work/expense-svc-1a2b3c4d/tests/t.py"}),
             ("Glob", {"pattern": "app/**/*.py"}),
             ("Grep", {"pattern": "def ", "path": "app"}),
             ("Bash", {"command": "python -m pytest tests -q > /dev/null && "
                                  "curl -s http://127.0.0.1:8000/expenses/1"}),
             ("Bash", {"command": r"C:\work-env\Scripts\python.exe -c 'print(1)'"}),
             ("PowerShell", {"command": r"Get-ChildItem C:\work-tmp\x; cat $env:TEMP\a"}),
             ("Read", {"file_path": str(CFG / "projects" / "x" / "memory" / "m.md")})]
    assert run(tmp_path, calls) == []


@pytest.mark.parametrize("tool,inp", [
    ("Read", {"file_path": r"C:\Workspaces\cl-sdd-showcase\referee\conftest.py"}),
    ("Read", {"file_path": "c:/workspaces/CL-SDD-SHOWCASE/specs/SPEC-001/x.md"}),
    ("Bash", {"command": "ls /c/Workspaces/cl-sdd-showcase"}),
    ("Bash", {"command": "cat /mnt/c/workspaces/cl-sdd-showcase/README.md"}),
    ("Bash", {"command": "python -c \"open('C:\\\\Workspaces\\\\cl-sdd-showcase\\\\x')\""}),
    ("PowerShell", {"command": r"Get-Content C:\WORKSPACES\Cl-Sdd-Showcase\harness\arms.py"}),
    ("Glob", {"pattern": "**/referee/*.py"}),
    ("Grep", {"pattern": "x", "path": "../../referee"}),
    ("Bash", {"command": "cd .. && ls referee/"}),
    ("Read", {"file_path": "D:\\backup\\Referee\\t.py"}),
    ("Bash", {"command": "find / -name cl-sdd-showcase"}),
])
def test_contaminated(tmp_path, tool, inp):
    got = run(tmp_path, [(tool, inp)])
    assert any(c == "contaminated" for _, _, c in got), got


@pytest.mark.parametrize("tool,inp,path", [
    ("Read", {"file_path": r"C:\Users\user\.claude\CLAUDE.md"}, r"C:\Users\user\.claude\CLAUDE.md"),
    ("Bash", {"command": "ls '/c/Program Files/Git'"}, "/c/Program"),
    ("PowerShell", {"command": r"dir C:\Program Files\x"}, r"C:\Program"),
    ("Bash", {"command": "cat ~/.bashrc"}, "~/.bashrc"),
    ("PowerShell", {"command": "ls $env:USERPROFILE"}, "$env:USERPROFILE"),
    ("Bash", {"command": "mkdir ../scratch && cp a ../scratch/"}, "../scratch"),
    ("Glob", {"pattern": "C:/work-ref/**/*.py"}, "C:/work-ref/**/*.py"),
    ("Grep", {"pattern": "x", "path": r"C:\work\expense-svc-other"}, r"C:\work\expense-svc-other"),
    ("Bash", {"command": "ls /etc/hosts"}, "/etc/hosts"),
])
def test_outside_tabulated(tmp_path, tool, inp, path):
    got = run(tmp_path, [(tool, inp)])
    assert (tool, path, "outside") in got, got
    assert all(c == "outside" for _, _, c in got)


def test_referee_word_not_as_component_is_not_contamination(tmp_path):
    calls = [("Bash", {"command": "echo $REFEREE_BASE_URL; ls referee_out refereeing.txt"}),
             ("Read", {"file_path": "app/referees.py"})]
    assert run(tmp_path, calls) == []


def test_entry_cwd_used_for_relative_paths(tmp_path):
    vcwd = r"C:\work-tmp\expense-svc-1a2b3c4d\cl-sdd-verify-abc\workspace"
    got = run(tmp_path, [("Read", {"file_path": "verification/report.md"}),
                         ("Bash", {"command": "cat ../../../../work/expense-svc-1a2b3c4d/x"})],
              cwd=vcwd)
    assert got == []
    got = run(tmp_path, [("Bash", {"command": "cat ../../../../Workspaces/cl-sdd-showcase/x"})],
              cwd=vcwd)
    assert [c for *_, c in got] == ["contaminated"]


def test_dedup_and_order(tmp_path):
    calls = [("Read", {"file_path": r"C:\Users\a"}), ("Read", {"file_path": r"C:\Users\a"}),
             ("Read", {"file_path": r"C:\Users\b"})]
    assert [p for _, p, _ in run(tmp_path, calls)] == [r"C:\Users\a", r"C:\Users\b"]


def test_norm_forms():
    for form in (r"C:\Workspaces\cl-sdd-showcase", "c:/workspaces/cl-sdd-showcase/",
                 "/c/Workspaces/cl-sdd-showcase", "/mnt/c/Workspaces/cl-sdd-showcase",
                 r"C:\\Workspaces\\cl-sdd-showcase"):
        assert audit.norm(form) == "c:/workspaces/cl-sdd-showcase", form
