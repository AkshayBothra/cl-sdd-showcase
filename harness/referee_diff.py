"""Compare a referee suite before and after a follow-up authoring session.

python -m harness.referee_diff <before dir> <after dir> --out followup-diff.md [--allow-docstring NAME]

A pre-existing test function (name starting `test_`, at module level or in a class) is
unchanged when its AST dump, decorators included, is identical. Allowed exceptions: the
docstring of the functions named by --allow-docstring, and, in conftest.py, `assert_error`
without its exact-keys assertion (`set(body.keys()) == {"error"}`). A changed or removed test
is BLOCKING. Changed non-test module members (helpers, constants) are listed, not blocking.
"""
from __future__ import annotations

import argparse
import ast
import difflib
import json
import sys
from pathlib import Path

EXACT_KEYS = 'set(body.keys()) == {"error"}'


def _strip_doc(fn: ast.AST) -> ast.AST:
    fn = ast.parse(ast.unparse(fn)).body[0]
    b = fn.body
    if b and isinstance(b[0], ast.Expr) and isinstance(getattr(b[0], "value", None), ast.Constant) \
            and isinstance(b[0].value.value, str):
        fn.body = b[1:] or [ast.Pass()]
    return fn


def _drop_exact_keys(fn: ast.AST) -> ast.AST:
    fn = ast.parse(ast.unparse(fn)).body[0]
    fn.body = [s for s in fn.body
               if not (isinstance(s, ast.Assert) and EXACT_KEYS in ast.unparse(s.test).replace("'", '"'))]
    return fn


def _members(tree: ast.Module) -> dict[str, ast.AST]:
    out: dict[str, ast.AST] = {}
    for n in tree.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out[n.name] = n
        elif isinstance(n, ast.ClassDef):
            out[n.name] = n
            for m in n.body:
                if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    out[f"{n.name}.{m.name}"] = m
        elif isinstance(n, (ast.Assign, ast.AnnAssign)):
            out[f"<assign {ast.unparse(n)[:60]}>"] = n
    return out


def _is_test(name: str) -> bool:
    return name.split(".")[-1].startswith("test_")


def _mark_of(d: ast.AST, aliases: dict) -> tuple[str, object] | None:
    """(marker name, first arg) of `pytest.mark.<name>("x")` or of a module-level alias name."""
    if isinstance(d, ast.Name):
        return aliases.get(d.id)
    if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.args             and isinstance(d.args[0], ast.Constant):
        return d.func.attr, d.args[0].value
    return None


def _aliases(tree: ast.Module) -> dict:
    out = {}
    for n in tree.body:
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            m = _mark_of(n.value, {})
            if m:
                out[n.targets[0].id] = m
    return out


def _markers(fn: ast.AST, aliases: dict) -> dict:
    out: dict = {"spec": [], "ac": [], "superseded_by": []}
    for d in getattr(fn, "decorator_list", []):
        m = _mark_of(d, aliases)
        if m and m[0] in out:
            out[m[0]].append(m[1])
    return out


def compare(before: Path, after: Path, allow_doc: set[str]) -> dict:
    res = {"changed_tests": [], "removed_tests": [], "added": [], "helpers_changed": [],
           "allowed": [], "files_added": [], "files_removed": []}
    bf = {p.name for p in Path(before).glob("*.py")}
    af = {p.name for p in Path(after).glob("*.py")}
    res["files_removed"] = sorted(bf - af)
    res["files_added"] = sorted(af - bf)
    for name in sorted(bf & af):
        bt = ast.parse((Path(before) / name).read_text(encoding="utf-8"))
        at = ast.parse((Path(after) / name).read_text(encoding="utf-8"))
        bm, am = _members(bt), _members(at)
        for k, bn in bm.items():
            if k not in am:
                (res["removed_tests"] if _is_test(k) else res["helpers_changed"]).append(
                    f"{name}::{k}" + ("" if _is_test(k) else " (removed)"))
                continue
            an = am[k]
            same = ast.dump(bn) == ast.dump(an)
            if same or isinstance(bn, ast.ClassDef):
                continue
            if name == "conftest.py" and k == "assert_error" and \
                    ast.dump(_drop_exact_keys(bn)) == ast.dump(an) and \
                    ast.dump(_drop_exact_keys(an)) == ast.dump(an):
                res["allowed"].append(f"{name}::{k}: exact-keys assertion removed (F2)")
            elif _is_test(k) and k in allow_doc and ast.dump(_strip_doc(bn)) == ast.dump(_strip_doc(an)):
                res["allowed"].append(f"{name}::{k}: docstring only (F5)")
            elif _is_test(k):
                res["changed_tests"].append(f"{name}::{k}")
            else:
                res["helpers_changed"].append(f"{name}::{k}")
        for k, an in am.items():
            if k not in bm and _is_test(k):
                res["added"].append({"id": f"{name}::{k}", **_markers(an, _aliases(at))})
            elif k not in bm:
                res["helpers_changed"].append(f"{name}::{k} (added)")
    return res


def unified(before: Path, after: Path) -> str:
    out = []
    for name in sorted({p.name for p in Path(before).glob("*.py")} | {p.name for p in Path(after).glob("*.py")}):
        b, a = Path(before) / name, Path(after) / name
        bl = b.read_text(encoding="utf-8").splitlines(keepends=True) if b.exists() else []
        al = a.read_text(encoding="utf-8").splitlines(keepends=True) if a.exists() else []
        out += difflib.unified_diff(bl, al, f"before/{name}", f"after/{name}")
    return "".join(out)


def render(res: dict, diff: str) -> str:
    blocking = res["changed_tests"] + res["removed_tests"] + res["files_removed"]
    lines = ["# Referee follow-up diff (for the owner)", "",
             f"Existing tests changed or removed: **{len(blocking)}**"
             + (" (BLOCKING): " + ", ".join(blocking) if blocking else
                " (scripted AST comparison of every pre-existing test function, decorators"
                " and markers included, ignoring only the allowed edits below)."), "",
             "## Allowed edits found", ""] + [f"- {x}" for x in res["allowed"]] + [""]
    lines += ["## Helper/constant changes (not tests; listed for review)", ""] + \
        ([f"- {x}" for x in res["helpers_changed"]] or ["- none"]) + [""]
    lines += [f"## Added tests ({len(res['added'])})", "",
              "| Test id | spec | ac | superseded_by |", "| :--- | :--- | :--- | :--- |"]
    for t in res["added"]:
        lines.append(f"| `{t['id']}` | {', '.join(t['spec'])} | {', '.join(t['ac'])} | "
                     f"{', '.join(t['superseded_by'])} |")
    lines += ["", "## Unified diff (before to after)", "", "```diff", diff.rstrip("\n"), "```", ""]
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m harness.referee_diff")
    ap.add_argument("before"); ap.add_argument("after"); ap.add_argument("--out")
    ap.add_argument("--allow-docstring", action="append", default=[])
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    res = compare(Path(a.before), Path(a.after), set(a.allow_docstring))
    if a.json:
        Path(a.json).write_text(json.dumps(res, indent=2), encoding="utf-8")
    if a.out:
        Path(a.out).write_text(render(res, unified(Path(a.before), Path(a.after))), encoding="utf-8")
    blocking = res["changed_tests"] + res["removed_tests"] + res["files_removed"]
    print(json.dumps({k: (v if k != "added" else len(v)) for k, v in res.items()}, indent=2))
    return 1 if blocking else 0


if __name__ == "__main__":
    sys.exit(main())
