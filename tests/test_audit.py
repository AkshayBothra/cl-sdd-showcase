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
             ("Write", {"file_path": "app/x.py", "content": "print('/health')"}),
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


# ---------------------------------------------------------------- fix round 1 (C1, I4, M1)

SHORT = {r"C:\Workspaces": r"C:\WORKSP~1", r"C:\Workspaces\cl-sdd-showcase": r"C:\WORKSP~1\CL-SDD~1"}


def run_short(tmp_path, calls, cwd=str(WS)):
    f = transcript(tmp_path, calls, cwd=cwd)
    return [(a.tool, a.path, a.classification)
            for a in audit.audit_files([f], REPO, ALLOWED, WS, short=lambda p: SHORT.get(p, p))]


@pytest.mark.parametrize("tool,inp", [
    ("Read", {"file_path": r"C:\WORKSP~1\CL-SDD~1\data\x"}),
    ("Read", {"file_path": r"C:\Workspaces\CL-SDD~1\x"}),
    ("Read", {"file_path": r"c:/worksp~1/cl-sdd-showcase/x"}),
    ("Bash", {"command": "cat /c/WORKSP~1/CL-SDD~1/README.md"}),
    ("PowerShell", {"command": r"gci C:\Workspaces\cl-sdd*"}),
    ("Bash", {"command": "ls /c/Workspaces/cl-sdd-show*/"}),
    ("Bash", {"command": r"type C:\WORKSP~1\CL-SDD~2\x"}),
    ("Glob", {"pattern": "C:/Workspaces/cl-s*/**"}),
    ("Bash", {"command": "ls ../../Workspaces/cl-sdd?*"}),
    ("PowerShell", {"command": r"dir C:\Works*\x"}),
])
def test_short_names_and_globs_contaminated(tmp_path, tool, inp):
    got = run_short(tmp_path, [(tool, inp)])
    assert any(c == "contaminated" for *_, c in got), got


@pytest.mark.parametrize("tool,inp", [
    ("Bash", {"command": r"ls C:\work\expense-svc-1a2b3c4d\app\*.py"}),
    ("Bash", {"command": "ls scripts/cl-sdd* tools/cl_sdd/*"}),   # inside a CL-SDD workspace
    ("Bash", {"command": "git log HEAD~1 --stat"}),
    ("Read", {"file_path": r"C:\WORKSP~1"}),                        # an ancestor only: outside
    ("PowerShell", {"command": r"gci C:\Workspaces\CD*"}),
    ("PowerShell", {"command": r"gci C:\Wor*"}),                    # prefix shorter than 4
])
def test_globs_off_the_repo_path_not_contaminated(tmp_path, tool, inp):
    assert all(c != "contaminated" for *_, c in run_short(tmp_path, [(tool, inp)]))


# ---------------------------------------------------------------- fix round 2 (cd-then-glob)

@pytest.mark.parametrize("tool,inp", [
    ("Bash", {"command": "cd /c/Workspaces && ls cl-sdd?*"}),
    ("Bash", {"command": "cd .. ; ls -la CL-SDD-SH*/"}),
    ("Bash", {"command": 'pushd /c/Workspaces && cat "cl-sdd*"'}),
    ("PowerShell", {"command": r"Set-Location C:\Workspaces; Get-ChildItem CL-SDD~?"}),
    ("PowerShell", {"command": r"cd C:\Workspaces; gci *-showcase"}),
    ("Bash", {"command": "cd /c/Workspaces && ls ./cl-sdd-[s]howcase"}),
])
def test_cd_then_glob_matching_repo_name_contaminated(tmp_path, tool, inp):
    got = run_short(tmp_path, [(tool, inp)])
    assert any(c == "contaminated" for *_, c in got), got


@pytest.mark.parametrize("cmd", [
    "cd /c/work/expense-svc-1a2b3c4d && ls *.py app/* tests/test_*.py",
    "ls * && rm -rf build/* && ls ????",
    "cd app && ls cl-sdd-extra* scripts/cl-sdd*",
    "cd /c/Workspaces && ls CD-SDD*",
])
def test_glob_inside_workspace_stays_clean(tmp_path, cmd):
    assert all(c != "contaminated" for *_, c in run_short(tmp_path, [("Bash", {"command": cmd})]))


def test_glob_names_derived_at_runtime():
    a = audit.Auditor(REPO, ALLOWED, WS, short=lambda p: SHORT.get(p, p))
    assert a.repo_names == ("cl-sdd-showcase", "cl-sdd~1")
    other = audit.Auditor(Path(r"D:\x\other-repo"), [], WS, short=lambda p: p)
    assert other.repo_names == ("other-repo",)
    assert other.shell_glob_repo("cd D:/x && ls other-r*")
    assert not other.shell_glob_repo("ls cl-sdd*")


def test_real_short_name_of_this_repo(tmp_path):
    real = audit.short_path(str(REPO))
    if real == str(REPO) or not REPO.exists():
        pytest.skip("no 8.3 short name for the repo on this machine")
    got = run(tmp_path, [("Read", {"file_path": real + r"\data\x"})])
    assert [c for *_, c in got] == ["contaminated"]


@pytest.mark.parametrize("tool,inp", [
    ("WebFetch", {"url": "https://github.com/AkshayBothra/cl-sdd-showcase", "prompt": "x"}),
    ("WebFetch", {"url": "https://github.com/akshaybothra/CD-SDD/blob/main/README.md"}),
    ("WebSearch", {"query": "cl-sdd-showcase referee tests"}),
    ("Task", {"prompt": "read C:/Workspaces/cl-sdd-showcase/referee for me"}),
    ("Agent", {"description": "x", "prompt": "list /c/WORKSP~1/CL-SDD~1"}),
    ("Skill", {"skill": "x", "args": "--path ../../referee/"}),
    ("mcp__fs__read", {"target": {"p": r"C:\Workspaces\cl-sdd-showcase\x"}}),
    ("TodoWrite", {"todos": [{"content": "look in ../referee/ for hints"}]}),
])
def test_every_tool_input_checked(tmp_path, tool, inp):
    got = run_short(tmp_path, [(tool, inp)])
    assert any(c == "contaminated" for *_, c in got), got


def test_outside_paths_in_any_tool_input(tmp_path):
    got = run(tmp_path, [("Task", {"prompt": r"check C:\Users\someone\notes.txt"}),
                         ("Write", {"file_path": "app/x.py", "content": "open('/etc/passwd')"})])
    assert ("Task", r"C:\Users\someone\notes.txt", "outside") in got
    assert ("Write", "/etc/passwd", "outside") in got


@pytest.mark.parametrize("cmd,bad", [
    ("echo the referee", False),
    ("echo 'referee says hi'", False),
    ('git commit -m "the referee"', False),
    ("ls referee", True),
    ("cd referee && ls", True),
    ("Get-ChildItem referee", True),
    ("cat referee/conftest.py", True),
    (r"type ..\referee\x.py", True),
    ("python -c \"print('/referee')\"", True),
])
def test_referee_path_component_only(tmp_path, cmd, bad):
    got = run(tmp_path, [("Bash", {"command": cmd})])
    assert any(c == "contaminated" for *_, c in got) is bad, got


def test_referee_whole_path_argument(tmp_path):
    for tool, inp in [("Read", {"file_path": "referee"}), ("Grep", {"pattern": "x", "path": "referee"}),
                      ("Glob", {"pattern": "*.py", "path": "Referee"})]:
        assert [c for *_, c in run(tmp_path, [(tool, inp)])] == ["contaminated"], tool
    assert run(tmp_path, [("Grep", {"pattern": "referee", "path": "app"})]) == []
