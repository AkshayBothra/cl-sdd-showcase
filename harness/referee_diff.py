"""Compare a referee suite before and after a follow-up edit, and prove what did not change.

python -m harness.referee_diff <before dir> <after dir> [--out followup-diff.md] [--json J]
                               [--allow-docstring TEST_NAME]

Every file under both directories is compared (recursively; __pycache__ ignored).
  * non-.py file added, removed or changed: BLOCKING.
  * .py file removed or added: BLOCKING (new tests go into existing files).
  * Within a .py file every module-level node of the BEFORE file must exist, AST-identical
    (decorators, parametrisation, markers, docstrings, bodies, constants, imports, pytestmark,
    class methods, fixtures), in the AFTER file; a changed or removed one is BLOCKING.
  * The only allow-list: the single exact-keys assertion `set(body.keys()) == {"error"}` removed
    from conftest.py `assert_error` (F2), and the docstring (only) of each test named with
    --allow-docstring (F5).
  * New test functions are listed as added. New helpers, constants and imports are listed (they
    cannot change an existing node). Names are compared across all binding kinds (def, class,
    assignment, import, for/with target, walrus): any name the BEFORE file bound must be bound
    exactly as often in the AFTER file, and an added `from x import *` is BLOCKING.
Deny by default: a module-scope `del` or `match` statement, a `global`/`nonlocal` statement,
or a reference to globals, vars, locals, setattr, delattr, exec, eval, compile, __import__,
importlib, sys.modules, __dict__ or __builtins__ is BLOCKING unless the BEFORE file had at least as
many of it. When an existing helper, fixture or constant is blocking, the existing tests that reach it are listed.
Not proven: that a new helper is correct, or what the new tests assert.
"""
from __future__ import annotations

import argparse
import ast
import difflib
import json
import sys
from collections import Counter
from pathlib import Path

EXACT_KEYS = 'set(body.keys()) == {"error"}'
_IGNORE_DIRS = {"__pycache__", ".pytest_cache"}


def _clone(node):
    return ast.parse(ast.unparse(node)).body[0]


def _strip_doc(fn):
    fn = _clone(fn)
    b = fn.body
    if b and isinstance(b[0], ast.Expr) and isinstance(getattr(b[0], "value", None), ast.Constant) \
            and isinstance(b[0].value.value, str):
        fn.body = b[1:] or [ast.Pass()]
    return fn


def _drop_exact_keys(fn):
    fn = _clone(fn)
    fn.body = [s for s in fn.body if not (
        isinstance(s, ast.Assert) and EXACT_KEYS in ast.unparse(s.test).replace("'", '"'))]
    return fn


def _targets(n) -> list[str]:
    ts = n.targets if isinstance(n, ast.Assign) else [n.target]
    out = []
    for t in ts:
        for x in ast.walk(t):
            if isinstance(x, ast.Name):
                out.append(x.id)
    return out


def units(tree: ast.Module) -> dict[str, ast.AST]:
    """Module-level nodes by key. Names bound by def/class/assign/import are the key, so a node
    cannot be confused with another one whose text is similar."""
    out: dict[str, ast.AST] = {}

    def put(key, node):
        k, i = key, 2
        while k in out:  # a rebinding keeps both, so the count of a key shows redefinition
            k, i = f"{key}#{i}", i + 1
        out[k] = node

    for idx, n in enumerate(tree.body):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            put(f"def {n.name}", n)
        elif isinstance(n, ast.ClassDef):
            put(f"class {n.name}", n)
        elif isinstance(n, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            names = _targets(n) if not isinstance(n, ast.AugAssign) else [ast.unparse(n.target)]
            put("assign " + ",".join(names) + ("+=" if isinstance(n, ast.AugAssign) else ""), n)
        elif isinstance(n, ast.Import):
            put("import " + ",".join((a.asname or a.name) for a in n.names), n)
        elif isinstance(n, ast.ImportFrom):
            put("import " + ",".join((a.asname or a.name) for a in n.names), n)
        elif idx == 0 and isinstance(n, ast.Expr) and isinstance(getattr(n, "value", None), ast.Constant):
            put("module docstring", n)
        else:
            put(f"stmt {type(n).__name__}: {ast.unparse(n)[:80]}", n)
    return out


class _Binder(ast.NodeVisitor):
    """Names bound at module scope, of any kind (def, class, assignment, import, for/with target,
    walrus). Does not descend into function, lambda or class bodies, which have their own scope."""

    def __init__(self):
        self.names: list[str] = []
        self.stars = 0
        self.dels: list[str] = []      # dump of each module-scope `del` and `match` statement

    def _target(self, t):
        for x in ast.walk(t):
            if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store):
                self.names.append(x.id)

    def visit_FunctionDef(self, n):
        self.names.append(n.name)
        for d in n.decorator_list + n.args.defaults:
            self.visit(d)

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, n):
        self.names.append(n.name)
        for d in n.decorator_list + n.bases:
            self.visit(d)

    def visit_Lambda(self, n):
        pass

    def visit_Assign(self, n):
        for t in n.targets:
            self._target(t)
        self.visit(n.value)

    def visit_AnnAssign(self, n):
        self._target(n.target)
        if n.value:
            self.visit(n.value)

    def visit_AugAssign(self, n):
        self._target(n.target)
        self.visit(n.value)

    def visit_NamedExpr(self, n):
        self._target(n.target)
        self.visit(n.value)

    def visit_For(self, n):
        self._target(n.target)
        self.generic_visit(n)

    visit_AsyncFor = visit_For

    def visit_With(self, n):
        for i in n.items:
            if i.optional_vars is not None:
                self._target(i.optional_vars)
        self.generic_visit(n)

    visit_AsyncWith = visit_With

    def visit_Import(self, n):
        for a in n.names:
            self.names.append(a.asname or a.name.split(".")[0])

    def visit_ImportFrom(self, n):
        for a in n.names:
            if a.name == "*":
                self.stars += 1
            else:
                self.names.append(a.asname or a.name)

    def visit_Delete(self, n):
        self.dels.append(ast.dump(n))

    def visit_Match(self, n):
        self.dels.append(ast.dump(n))
        for x in ast.walk(n):
            if isinstance(x, (ast.MatchAs, ast.MatchStar)) and x.name:
                self.names.append(x.name)
            elif isinstance(x, ast.MatchMapping) and x.rest:
                self.names.append(x.rest)
        self.generic_visit(n)

    def visit_ExceptHandler(self, n):
        if n.name:
            self.names.append(n.name)
        self.generic_visit(n)


def bindings(tree: ast.Module) -> tuple[Counter, int]:
    b = _Binder()
    for n in tree.body:
        b.visit(n)
    return Counter(b.names), b.stars


def module_dels(tree: ast.Module) -> Counter:
    """Module-scope `del` and `match` statements (at any nesting outside function bodies)."""
    b = _Binder()
    for n in tree.body:
        b.visit(n)
    return Counter(b.dels)


def scope_escapes(tree: ast.Module) -> Counter:
    """`global` / `nonlocal` statements anywhere, by dump."""
    return Counter(ast.dump(x) for x in ast.walk(tree) if isinstance(x, (ast.Global, ast.Nonlocal)))


DYNAMIC = {"globals", "vars", "locals", "setattr", "delattr", "exec", "eval", "compile",
           "__import__", "importlib", "__dict__", "__builtins__"}


def dynamic_refs(tree: ast.Module) -> Counter:
    """References that can rebind or inspect module names dynamically, anywhere in the file."""
    c: Counter = Counter()
    for x in ast.walk(tree):
        if isinstance(x, ast.Name) and x.id in DYNAMIC:
            c[x.id] += 1
        elif isinstance(x, ast.Attribute):
            if x.attr in DYNAMIC:
                c[x.attr] += 1
            elif x.attr == "modules" and isinstance(x.value, ast.Name) and x.value.id == "sys":
                c["sys.modules"] += 1
        elif isinstance(x, (ast.Import, ast.ImportFrom)):
            for a in x.names:
                if a.name.split(".")[0] in DYNAMIC or a.name in DYNAMIC:
                    c[a.name.split(".")[0]] += 1
            if isinstance(x, ast.ImportFrom) and x.module and x.module.split(".")[0] in DYNAMIC:
                c[x.module.split(".")[0]] += 1
                if x.module == "sys" and any(a.name == "modules" for a in x.names):
                    c["sys.modules"] += 1
        if isinstance(x, ast.ImportFrom) and x.module == "sys" and any(a.name == "modules" for a in x.names):
            c["sys.modules"] += 1
    return c


def _is_test_key(key: str) -> bool:
    return key.startswith("def test_")


def _method_diffs(b: ast.ClassDef, a: ast.ClassDef) -> list[str]:
    fn = (ast.FunctionDef, ast.AsyncFunctionDef)
    bm = {m.name: m for m in b.body if isinstance(m, fn)}
    am = {m.name: m for m in a.body if isinstance(m, fn)}
    out = [f"{b.name}.{k}" for k, m in bm.items() if k not in am or ast.dump(m) != ast.dump(am[k])]
    out += [f"{b.name}.{k} (added)" for k in am if k not in bm]
    rest_b = [ast.dump(x) for x in b.body if not isinstance(x, fn)]
    rest_a = [ast.dump(x) for x in a.body if not isinstance(x, fn)]
    if rest_b != rest_a or [ast.dump(x) for x in b.bases] != [ast.dump(x) for x in a.bases] \
            or [ast.dump(x) for x in b.decorator_list] != [ast.dump(x) for x in a.decorator_list]:
        out.append(f"{b.name} (class attributes, bases or decorators)")
    return out


def _refs(node: ast.AST) -> set[str]:
    r = set()
    for x in ast.walk(node):
        if isinstance(x, ast.Name):
            r.add(x.id)
        elif isinstance(x, ast.Attribute):
            r.add(x.attr)
    return r


def _callers(changed_names: set[str], before: dict[Path, ast.Module], file: Path) -> list[str]:
    """Existing tests that reach a changed name (through helper functions of the same file;
    conftest names reach every test of the suite)."""
    tests = []
    for f, tree in before.items():
        us = units(tree)
        helpers = {k[4:]: n for k, n in us.items() if k.startswith("def ") and not _is_test_key(k)}
        reach = set(changed_names)
        grew = True
        while grew:
            grew = False
            for name, n in helpers.items():
                if name not in reach and _refs(n) & reach:
                    reach.add(name)
                    grew = True
        for k, n in us.items():
            if not _is_test_key(k):
                continue
            if f.name == file.name or file.name == "conftest.py":
                if _refs(n) & reach or file.name == "conftest.py" and f.name != "conftest.py":
                    tests.append(f"{f.name}::{k[4:]}")
    return sorted(set(tests))


def _files(root: Path) -> dict[Path, Path]:
    return {p.relative_to(root): p for p in sorted(Path(root).rglob("*"))
            if p.is_file() and not (set(p.relative_to(root).parts) & _IGNORE_DIRS)
            and p.suffix != ".pyc"}


def compare(before: Path, after: Path, allow_doc: set[str]) -> dict:
    res = {"compared_tests": 0, "compared_nonTest_nodes": 0, "blocking": [], "allowed": [],
           "added_tests": [], "added_nodes": [], "callers_of_changed": {}}
    bf, af = _files(Path(before)), _files(Path(after))
    for rel in sorted(set(bf) | set(af)):
        if rel not in af:
            res["blocking"].append(f"{rel.as_posix()}: file removed")
        elif rel not in bf:
            res["blocking"].append(f"{rel.as_posix()}: file added")
        elif rel.suffix != ".py":
            if bf[rel].read_bytes().replace(b"\r\n", b"\n") != af[rel].read_bytes().replace(b"\r\n", b"\n"):
                res["blocking"].append(f"{rel.as_posix()}: non-.py file changed")
    for rel in sorted(set(bf) & set(af)):
        if rel.suffix != ".py":
            continue
        bt = ast.parse(bf[rel].read_text(encoding="utf-8"))
        at = ast.parse(af[rel].read_text(encoding="utf-8"))
        bu, au = units(bt), units(at)
        name = rel.as_posix()
        for key, bn in bu.items():
            is_test = _is_test_key(key)
            res["compared_tests" if is_test else "compared_nonTest_nodes"] += 1
            an = au.get(key)
            if an is None:
                res["blocking"].append(f"{name}: {key} removed or renamed")
                continue
            if ast.dump(bn) == ast.dump(an):
                continue
            if name == "conftest.py" and key == "def assert_error" and \
                    ast.dump(_drop_exact_keys(bn)) == ast.dump(an):
                res["allowed"].append(f"{name}: assert_error without the exact-keys assertion (F2)")
            elif is_test and key[4:] in allow_doc and ast.dump(_strip_doc(bn)) == ast.dump(_strip_doc(an)):
                res["allowed"].append(f"{name}: {key[4:]} docstring only (F5)")
            else:
                what = key
                if isinstance(bn, ast.ClassDef) and isinstance(an, ast.ClassDef):
                    what += " [" + ", ".join(_method_diffs(bn, an)) + "]"
                res["blocking"].append(f"{name}: {what} changed")
                if not is_test:
                    nm = key.split(" ", 1)[1].split(",")[0].split(" ")[0]
                    names = {nm} | ({m.name for m in bn.body if isinstance(m, ast.FunctionDef)}
                                    if isinstance(bn, ast.ClassDef) else set())
                    res["callers_of_changed"][f"{name}: {key}"] = _callers(
                        names, {Path(p.name): ast.parse(bf[p].read_text(encoding="utf-8"))
                                for p in bf if p.suffix == ".py"}, Path(rel.name))
        bbind, bstars = bindings(bt)
        abind, astars = bindings(at)
        for nm, c in sorted(bbind.items()):
            if abind[nm] != c:
                res["blocking"].append(
                    f"{name}: name {nm!r} is bound {abind[nm]}x after, {c}x before "
                    "(rebound, shadowed or removed)")
        for label, fb, fa in (("module-scope del/match statement", module_dels(bt), module_dels(at)),
                              ("global/nonlocal statement", scope_escapes(bt), scope_escapes(at))):
            if sum((fa - fb).values()):
                res["blocking"].append(f"{name}: new {label} (denied unless the BEFORE file had it)")
        new_dyn = dynamic_refs(at) - dynamic_refs(bt)
        if new_dyn:
            res["blocking"].append(f"{name}: new reference to {sorted(new_dyn)} "
                                   "(dynamic namespace access is denied)")
        if astars > bstars:
            res["blocking"].append(f"{name}: star import added")
        for key, an in au.items():
            if key in bu:
                continue
            nm = key.split("#")[0].split(" ", 1)[-1].split(",")[0].rstrip("+=")
            if nm in bbind and ("#" in key or not key.startswith("assign")):
                continue  # a name that already existed: blocked above, never listed as added
            if _is_test_key(key.split("#")[0]):
                res["added_tests"].append({"id": f"{name}::{key[4:].split('#')[0]}",
                                           **_markers(an, _aliases(at))})
            else:
                res["added_nodes"].append(f"{name}: {key}")
    return res


def _mark_of(d, aliases):
    if isinstance(d, ast.Name):
        return aliases.get(d.id)
    if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.args \
            and isinstance(d.args[0], ast.Constant):
        return d.func.attr, d.args[0].value
    return None


def _aliases(tree):
    out = {}
    for n in tree.body:
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            m = _mark_of(n.value, {})
            if m:
                out[n.targets[0].id] = m
    return out


def _markers(fn, aliases):
    out = {"spec": [], "ac": [], "superseded_by": []}
    for d in getattr(fn, "decorator_list", []):
        m = _mark_of(d, aliases)
        if m and m[0] in out:
            out[m[0]].append(m[1])
    return out


def unified(before: Path, after: Path) -> str:
    bf, af = _files(Path(before)), _files(Path(after))
    out = []
    for rel in sorted(set(bf) | set(af)):
        if rel.suffix != ".py":
            continue
        bl = bf[rel].read_text(encoding="utf-8").splitlines(keepends=True) if rel in bf else []
        al = af[rel].read_text(encoding="utf-8").splitlines(keepends=True) if rel in af else []
        out += difflib.unified_diff(bl, al, f"before/{rel.as_posix()}", f"after/{rel.as_posix()}")
    return "".join(out)


def render(res: dict, diff: str) -> str:
    blocking = res["blocking"]
    head = (f"The script compared the AST of **{res['compared_tests']} pre-existing test functions** "
            f"(decorators, parametrisation, markers, docstring and body) and **"
            f"{res['compared_nonTest_nodes']} other pre-existing module-level nodes** (helpers, "
            "fixtures, class methods, constants, imports, pytestmark), and compared every other file "
            "byte for byte. "
            + (f"Result: **BLOCKING, {len(blocking)} change(s)**: " + "; ".join(blocking)
               if blocking else
               "Result: **0 changed or removed**, except the allow-listed edits below. The script "
               "does not prove that the added helpers or tests are correct."))
    lines = ["# Referee follow-up diff (for the owner)", "", head, "",
             "## Allow-listed edits found", ""] + ([f"- {x}" for x in res["allowed"]] or ["- none"]) + [""]
    if res["callers_of_changed"]:
        lines += ["## Existing tests reaching a changed helper", ""]
        for k, v in res["callers_of_changed"].items():
            lines.append(f"- {k}: {len(v)} test(s)" + (": " + ", ".join(v[:20]) if v else ""))
        lines.append("")
    lines += ["## New module-level helpers, constants and imports (nothing existing was touched)", ""] + \
        ([f"- {x}" for x in res["added_nodes"]] or ["- none"]) + [""]
    lines += [f"## Added tests ({len(res['added_tests'])} functions)", "",
              "| Test id | spec | ac | superseded_by |", "| :--- | :--- | :--- | :--- |"]
    for t in res["added_tests"]:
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
    print(json.dumps({**res, "added_tests": len(res["added_tests"]),
                      "added_nodes": len(res["added_nodes"])}, indent=2))
    return 1 if res["blocking"] else 0


if __name__ == "__main__":
    sys.exit(main())
