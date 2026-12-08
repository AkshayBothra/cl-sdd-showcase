"""Exploratory "green-subset" mutation measure (NOT pre-registered; see docs/mutation-green.md).

`cl-sdd mutate` refuses to score a run whose test command is red on the unmutated code. The
pre-registered result (data/mutation.csv) keeps that refusal. This module applies ONE rule to every
run: run the pre-registered test command without -x, deselect/ignore what is red (at most
MAX_REPEATS reruns), and score the remaining green subset with the same `cl-sdd mutate SPEC-004`.
Nothing here touches data/mutation.csv, data/mutation/ or the primary code path."""
from __future__ import annotations

import csv
import os
import re
import secrets
import shlex
import subprocess
from pathlib import Path
from typing import Callable

from . import analyze, arms
from .env import ARM_VENV, ensure_venv
from .referee import TMP_ROOT, remove_tree

BASE_ARGS = ["python", "-m", "pytest", "tests"]
COLLECT_FLAGS = ["--collect-only", "-q", "-p", "no:cacheprovider"]
_NODEID_LINE = re.compile(r"^[\w./\\-]+\.py::")
EXPLORE_FLAGS = ["-q", "-p", "no:cacheprovider", "-rfE"]  # the pre-registered -x is dropped
FINAL_FLAGS = ["-x", "-q"]                                 # as pre-registered
MAX_CMD_CHARS = 7000  # cmd.exe fails at 8191; above this the exclusions go to an @file
ARGS_FILE = "mutation-green-args.txt"
MAX_REPEATS = 3  # reruns after the first (unexcluded) run: at most 4 pytest runs per test run
REUSE_NOTE = "pre-registered command green; primary result reused"
NOT_RUN_NOTE = "not run"
_TEST_CMD_LINE = re.compile(r'^test_command = .*$', re.M)
_STATUS_RE = re.compile(r"^(FAILED|ERROR) (.+)$")

# runner(copy, env, command string) -> (exit code, output); run with shell=True like cl-sdd verify
PytestRunner = Callable[[Path, dict, str], "tuple[int, str]"]


def _split_nodeid(rest: str) -> str:
    """The node id at the start of `rest` (the text after FAILED/ERROR): ends at the first ' - '
    outside [...] (parameter ids may themselves contain ' - ')."""
    depth = 0
    for i, ch in enumerate(rest):
        if ch == "[":
            depth += 1
        elif ch == "]" and depth:
            depth -= 1
        elif depth == 0 and rest.startswith(" - ", i):
            return rest[:i].strip()
    return rest.strip()


def _norm_path(p: str) -> str:
    p = p.replace("\\", "/")
    return p[2:] if p.startswith("./") else p


def parse_exclusions(output: str) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """(deselects, ignores) from a `-rfE` short summary, each a list of (target, reason line).
    FAILED <nodeid> and ERROR <nodeid> (fixture/setup error, has '::') -> deselect;
    ERROR <path> (collection error, no '::') -> ignore the file. Backslash paths are normalised
    to '/'; only the file part of a node id is touched, never its [parameters]."""
    des: dict[str, str] = {}
    ign: dict[str, str] = {}
    for raw in output.splitlines():
        line = raw.strip()
        m = _STATUS_RE.match(line)
        if not m:
            continue
        status, rest = m.groups()
        target = _split_nodeid(rest)
        if not target or target.startswith("collecting "):
            continue
        if "::" in target:
            path, sep, tail = target.partition("::")
            des.setdefault(_norm_path(path) + sep + tail, line)
        elif status == "ERROR":
            ign.setdefault(_norm_path(target), line)
        # a bare `FAILED <path>` has no node id to deselect: left red, caught by no-progress
    return list(des.items()), list(ign.items())


def _args(deselects: list[str], ignores: list[str], flags: list[str]) -> list[str]:
    out = list(BASE_ARGS)
    for d in deselects:
        out += ["--deselect", d]
    for i in ignores:
        out += ["--ignore", i]
    return out + flags


_CMD_SPECIAL = set("[]()&|^<>%!;,= '")


def quote_arg(a: str, windows: bool | None = None) -> str:
    """One shell argument. cmd.exe (what cl-sdd's shell=True uses on Windows) does not honour
    single quotes: use subprocess.list2cmdline, and always double-quote an argument holding
    brackets or other cmd/pytest-id characters. POSIX: shlex.quote. `windows` overrides os.name."""
    if not (os.name == "nt" if windows is None else windows):
        return shlex.quote(a)
    if "%" in a:
        raise ValueError(f"cannot quote {a!r} for cmd.exe: '%' would be expanded")
    q = subprocess.list2cmdline([a])
    return '"' + q + '"' if not q.startswith('"') and _CMD_SPECIAL & set(a) else q


def _inline_command(deselects: list[str], ignores: list[str], flags: list[str],
                    windows: bool | None) -> str:
    args = _args(deselects, ignores, flags)
    return " ".join(a if i < len(BASE_ARGS) else quote_arg(a, windows) for i, a in enumerate(args))


def uses_args_file(deselects: list[str], ignores: list[str], windows: bool | None = None) -> bool:
    """True when any of the probe, collect-only or written command would exceed MAX_CMD_CHARS
    inline (cmd.exe's limit is 8191). One decision per exclusion set, so all three agree."""
    return any(len(_inline_command(deselects, ignores, f, windows)) > MAX_CMD_CHARS
               for f in (EXPLORE_FLAGS, COLLECT_FLAGS, FINAL_FLAGS))


def args_file_text(deselects: list[str], ignores: list[str]) -> str:
    """One argument per line, unquoted (pytest `@file`)."""
    return "".join(a + "\n" for a in _args(deselects, ignores, [])[len(BASE_ARGS):])


def command_string(deselects: list[str], ignores: list[str], flags: list[str],
                   windows: bool | None = None, copy: Path | None = None) -> str:
    """The shell command. Inline while short; above MAX_CMD_CHARS the exclusions go to
    ARGS_FILE at the sandbox repo root (written when `copy` is given) and the command is
    `python -m pytest tests @ARGS_FILE <flags>`. Quoting is validated either way, so a refusal
    (e.g. '%' in a base id on Windows) is the same in both forms."""
    inline = _inline_command(deselects, ignores, flags, windows)
    if not uses_args_file(deselects, ignores, windows):
        return inline
    if copy is not None:
        (Path(copy) / ARGS_FILE).write_text(args_file_text(deselects, ignores), encoding="utf-8",
                                            newline="\n")
    return " ".join([*BASE_ARGS, "@" + ARGS_FILE, *flags])


def test_command(deselects: list[str], ignores: list[str], windows: bool | None = None,
                 copy: Path | None = None) -> str:
    """The [mutate].test_command to score with: the pre-registered command plus the exclusions."""
    return command_string(deselects, ignores, FINAL_FLAGS, windows, copy)


def _nothing_collected(code: int, output: str) -> bool:
    return code == 5 or bool(re.search(r"no tests ran|collected 0 items", output))


def _percent_base(node_id: str, windows: bool | None) -> str | None:
    """On Windows, a node id holding '%' cannot be quoted for cmd.exe: its parametrize base
    (the id with the trailing [...] stripped) is deselected instead. None when no substitution
    applies (POSIX, no '%', or no [...] to strip); a base that still has '%' stays refused later
    by quote_arg."""
    if not (os.name == "nt" if windows is None else windows) or "%" not in node_id:
        return None
    if not node_id.endswith("]") or "[" not in node_id:
        return None
    return node_id[:node_id.index("[")]


def find_green_command(run: PytestRunner, copy: Path, env: dict, log: list[str],
                       windows: bool | None = None) -> dict:
    """Iterate the exclusion rule. Returns {green, deselects, ignores, note, command}.
    `log` receives every pass, every exclusion and its reason line."""
    des: dict[str, str] = {}
    ign: dict[str, str] = {}
    subst: dict[str, str] = {}  # original '%' node id -> the base deselected instead
    for n in range(MAX_REPEATS + 1):
        cmd = command_string(list(des), list(ign), EXPLORE_FLAGS, windows, copy)
        code, output = run(copy, env, cmd)
        form = "args file" if "@" + ARGS_FILE in cmd else "inline"
        log.append(f"== pass {n + 1} ({form}): {cmd}\nexit {code}")
        if code == 0:
            log.append("green")
            return {"green": True, "deselects": list(des), "ignores": list(ign), "note": "",
                    "command": test_command(list(des), list(ign), windows, copy),
                    "args_file": uses_args_file(list(des), list(ign), windows)}
        if _nothing_collected(code, output):
            log.append("nothing collected")
            return {"green": False, "deselects": list(des), "ignores": list(ign),
                    "note": "nothing remains collected after exclusions", "command": None}
        new_d, new_i = parse_exclusions(output)
        new_d = [(t, r) for t, r in new_d if t not in des and t not in subst]
        new_i = [(t, r) for t, r in new_i if t not in ign]
        if not new_d and not new_i:
            tail = " | ".join(output.strip().splitlines()[-3:])
            log.append(f"red, nothing new to exclude: {tail}")
            return {"green": False, "deselects": list(des), "ignores": list(ign),
                    "note": f"still red after exclusions: no new FAILED/ERROR to exclude (exit {code})"
                            + ("; the command line is too long for the shell"
                               if "too long" in output else ""),
                    "command": None}
        if n == MAX_REPEATS:
            log.append(f"red after {MAX_REPEATS} reruns; unapplied: "
                       + "; ".join(r for _, r in new_d + new_i))
            return {"green": False, "deselects": list(des), "ignores": list(ign),
                    "note": f"still red after {MAX_REPEATS} exclusion rounds", "command": None}
        for t, r in new_d:
            base = _percent_base(t, windows)
            if base is not None:
                subst[t] = base
                log.append(f"substitute {t}\n    with parametrize base {base}: cmd.exe would "
                           "expand '%' in the node id; --deselect is prefix-matched, so every "
                           f"parametrization of the test is removed\n    reason: {r}")
                t = base
                if t in des:
                    continue
            des[t] = r
            log.append(f"deselect {t}\n    reason: {r}")
        for t, r in new_i:
            ign[t] = r
            log.append(f"ignore {t}\n    reason: {r}")
    raise AssertionError("unreachable")


def count_collected(run: PytestRunner, copy: Path, env: dict, deselects: list[str],
                    ignores: list[str], windows: bool | None = None) -> tuple[int | None, str]:
    """(node ids collected under these exclusions, why-not). Never estimated: a collection
    error or exit other than 0 gives (None, reason)."""
    cmd = command_string(deselects, ignores, COLLECT_FLAGS, windows, copy)
    code, output = run(copy, env, cmd)
    if code != 0:
        tail = " | ".join(output.strip().splitlines()[-2:])
        return None, f"collect-only exit {code}: {tail}"
    return sum(1 for ln in output.splitlines() if _NODEID_LINE.match(ln.strip())), ""


def _default_runner() -> PytestRunner:
    """The probe runs the command string exactly as `cl-sdd mutate` will: shell=True, the same
    env (arm venv first on PATH, so `python` resolves identically)."""
    def run(copy: Path, env: dict, cmd: str) -> tuple[int, str]:
        r = subprocess.run(cmd, shell=True, cwd=str(copy), env=env, stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        return r.returncode, r.stdout.decode("utf-8", errors="replace")
    return run


def run_mutation_green(code_dir: Path, *, repo: Path, clsdd_repo: Path, python: Path,
                       tmp_root: Path = TMP_ROOT, log: Path | None = None,
                       pytest_runner: PytestRunner | None = None,
                       windows: bool | None = None) -> dict:
    """Green-subset mutation of one final snapshot, in the same sandbox as analyze.run_mutation.
    Returns total/killed/timeouts/excluded_tests/excluded_files/notes (scores None when there is
    no green subset or `cl-sdd mutate` fails)."""
    runner = pytest_runner or _default_runner()
    base = Path(tmp_root) / f"mutate-green-{secrets.token_hex(4)}"
    res = {"total": None, "killed": None, "timeouts": None, "excluded_tests": None,
           "excluded_files": None, "collected_full": None, "collected_scored": None}
    lines: list[str] = []

    def flush() -> None:
        if log is not None:
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text("\n".join(lines) + "\n", encoding="utf-8")

    try:
        try:
            copy, env = analyze._build_sandbox(code_dir, repo=repo, clsdd_repo=clsdd_repo,
                                               python=python, base=base)
        except analyze.MutationSetupError as e:
            lines.append(f"CL-SDD install failed: {e}")
            flush()
            return {**res, "notes": f"CL-SDD install failed: {e}"}
        try:
            found = find_green_command(runner, copy, env, lines, windows)
        except ValueError as e:
            lines.append(f"command construction refused: {e}")
            flush()
            return {**res, "notes": f"command construction refused: {e}"}
        res["excluded_tests"] = len(found["deselects"])
        res["excluded_files"] = len(found["ignores"])
        if not found["green"]:
            flush()
            return {**res, "notes": found["note"]}
        lines.append(f"exclusion form: {'args file ' + ARGS_FILE if found['args_file'] else 'inline'}")
        lines.append(f"[mutate].test_command = {found['command']}")
        # --deselect matches by prefix, so measure what the exclusions really removed
        notes = []
        for key, des, ign in (("collected_full", [], []),
                              ("collected_scored", found["deselects"], found["ignores"])):
            n, why = count_collected(runner, copy, env, des, ign, windows)
            res[key] = n
            lines.append(f"{key}: {n if n is not None else 'unavailable'}" + (f" ({why})" if why else ""))
            if why:
                notes.append(f"{key} unavailable: {why}")
        flush()
        cfg = copy / "cl-sdd.config.toml"
        text = cfg.read_text(encoding="utf-8")
        text, n = _TEST_CMD_LINE.subn(
            lambda _m: "test_command = " + _toml_str(found["command"]), text)
        if n != 1:
            lines.append(f"config: test_command matched {n}x, expected 1")
            flush()
            return {**res, "notes": f"config: test_command line matched {n}x, expected 1"}
        cfg.write_text(text, encoding="utf-8")
        scored = analyze._mutate_and_score(copy, env, log, log_prefix="\n== cl-sdd mutate SPEC-004\n")
        scored["notes"] = "; ".join(filter(None, [scored.get("notes"), *notes]))
        return {**res, **scored}
    finally:
        remove_tree(base)


def _toml_str(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


# ------------------------------------------------------------------ rows


def _read_primary(path: Path) -> dict[tuple[str, str], dict]:
    if not Path(path).is_file():
        return {}
    with open(path, newline="", encoding="utf-8") as f:
        return {(r["arm"], str(r["run"])): r for r in csv.DictReader(f)}


def _was_green(row: dict | None) -> bool:
    """Pre-registered command green: the primary row has a score and no note."""
    if not row or (row.get("notes") or "").strip():
        return False
    return all((row.get(k) or "").strip() != "" for k in ("total", "killed", "timeouts"))


def mutation_green_rows(runs_root: Path, primary_csv: Path, runner: Callable[[str, int, Path], dict],
                        only: list[str] | None = None) -> list[dict]:
    """One row per run. `only` (['clsdd-1', ...]) restricts which runs are executed; the others
    reuse a green primary row (0 exclusions) or get an empty `not run` row."""
    primary = _read_primary(primary_csv)
    chosen = None if not only else {o.strip() for o in only}
    rows = []
    for arm, run, rd in analyze._runs(runs_root):
        row: dict = {"arm": arm, "run": run}
        if chosen is not None and f"{arm}-{run}" not in chosen:
            p = primary.get((arm, str(run)))
            if _was_green(p):
                row.update({k: p[k] for k in ("total", "killed", "timeouts", "catch_rate")},
                           excluded_tests=0, excluded_files=0,
                           collected_full=None, collected_scored=None, notes=REUSE_NOTE)
            else:
                row["notes"] = NOT_RUN_NOTE
            rows.append(row)
            continue
        final = rd / analyze.FINAL_SPEC
        if not analyze._has_snapshot(final):
            row["notes"] = f"no {analyze.FINAL_SPEC} code snapshot (run incomplete): mutation not run"
            rows.append(row)
            continue
        res = runner(arm, run, final / "code")
        row.update(total=res.get("total"), killed=res.get("killed"), timeouts=res.get("timeouts"),
                   excluded_tests=res.get("excluded_tests"),
                   excluded_files=res.get("excluded_files"),
                   collected_full=res.get("collected_full"),
                   collected_scored=res.get("collected_scored"), notes=res.get("notes") or "")
        if isinstance(row["total"], int) and isinstance(row["killed"], int):
            if row["total"] > 0:
                row["catch_rate"] = round(row["killed"] / row["total"], 4)
            else:
                row["notes"] = "; ".join(filter(None, [row["notes"], "no mutants: rate undefined"]))
        rows.append(row)
    return rows


def run(repo: Path = arms.REPO, runs: Path | None = None, out: Path | None = None, *,
        clsdd_repo: Path = arms.DEFAULT_CLSDD_REPO, only: list[str] | None = None,
        python: Path | None = None, tmp_root: Path = TMP_ROOT,
        runner: Callable[[str, int, Path], dict] | None = None) -> list[dict]:
    repo = Path(repo)
    runs = Path(runs) if runs else repo / "runs"
    out = Path(out) if out else repo / "data"
    if runner is None:
        py = Path(python) if python else ensure_venv(repo, ARM_VENV)

        def runner(arm: str, run_: int, code_dir: Path) -> dict:
            return run_mutation_green(code_dir, repo=repo, clsdd_repo=Path(clsdd_repo), python=py,
                                      tmp_root=tmp_root,
                                      log=out / "mutation-green" / f"{arm}-{run_}.txt")
    rows = mutation_green_rows(runs, out / "mutation.csv", runner, only)
    analyze._write_csv(out / "mutation-green.csv", "mutation-green.csv", rows)
    return rows
