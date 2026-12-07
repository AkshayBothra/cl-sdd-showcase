"""harness.referee_diff: what blocks and what is allowed."""
import json
import shutil

from harness import referee_diff as rd

CONF = '''
import re
import pytest
LIMIT = 5
class Api:
    def get(self, i):
        return i
    def post(self, i):
        return i
@pytest.fixture
def api():
    return Api()
def assert_error(body):
    assert set(body.keys()) == {"error"}
    assert "error" in body
'''
T1 = '''
import pytest
from datetime import datetime
spec = pytest.mark.spec("SPEC-001")
def helper(x):
    return x
@spec
@pytest.mark.ac("AC1")
def test_a(api):
    """doc a"""
    assert helper(1) == 1
def test_b(api):
    """doc b"""
    assert api.get(1) == 1 and LIMIT
'''


def mk(tmp_path, name, files):
    n = 0
    while (tmp_path / f"{name}{n}").exists():
        n += 1
    d = tmp_path / f"{name}{n}"
    d.mkdir()
    for k, v in files.items():
        (d / k).write_text(v)
    return d


def run(tmp_path, conf=CONF, t1=T1, allow=(), extra=None, before_extra=None):
    b = mk(tmp_path, "b", {"conftest.py": CONF, "test_x.py": T1, **(before_extra or {})})
    a = mk(tmp_path, "a", {"conftest.py": conf, "test_x.py": t1, **(extra or {})})
    return rd.compare(b, a, set(allow))


def blocking(r):
    return " | ".join(r["blocking"])


def test_identical_is_clean_and_counts(tmp_path):
    r = run(tmp_path)
    assert r["blocking"] == [] and r["compared_tests"] == 2


def test_new_tests_helpers_and_imports_listed_not_blocking(tmp_path):
    t1 = T1 + '\nimport re\nNEW = 1\ndef new_helper():\n    return 1\n@spec\n@pytest.mark.ac("AC5")\ndef test_new():\n    pass\n'
    r = run(tmp_path, t1=t1)
    assert r["blocking"] == []
    assert r["added_tests"] == [{"id": "test_x.py::test_new", "spec": ["SPEC-001"],
                                 "ac": ["AC5"], "superseded_by": []}]
    assert len(r["added_nodes"]) == 3


def test_allow_list_f2_and_f5_only(tmp_path):
    conf = CONF.replace('    assert set(body.keys()) == {"error"}\n', "")
    r = run(tmp_path, conf=conf, t1=T1.replace("doc b", "other"), allow=["test_b"])
    assert r["blocking"] == [] and len(r["allowed"]) == 2


def test_test_body_and_marker_changes_block(tmp_path):
    assert "test_b" in blocking(run(tmp_path, t1=T1.replace("and LIMIT", "and 1")))
    assert "test_a" in blocking(run(tmp_path, t1=T1.replace('@pytest.mark.ac("AC1")', '@pytest.mark.ac("AC2")')))
    assert "removed" in blocking(run(tmp_path, t1=T1.replace("def test_b", "def test_c")))
    assert "test_b" in blocking(run(tmp_path, t1=T1.replace("doc b", "new").replace("1 and", "2 and"), allow=["test_b"]))
    assert "test_b" in blocking(run(tmp_path, t1=T1.replace("doc b", "new")))  # docstring not allowed unless listed


def test_assert_error_other_edit_blocks(tmp_path):
    conf = CONF.replace('    assert "error" in body\n', "")
    assert "assert_error" in blocking(run(tmp_path, conf=conf))
    conf2 = CONF.replace('    assert set(body.keys()) == {"error"}\n', "").replace('"error" in body', '"x" in body')
    assert "assert_error" in blocking(run(tmp_path, conf=conf2))


def test_helper_body_edit_blocks_and_lists_callers(tmp_path):
    r = run(tmp_path, t1=T1.replace("    return x\n", "    return x + 0\n"))
    assert "def helper" in blocking(r)
    callers = next(iter(r["callers_of_changed"].values()))
    assert callers == ["test_x.py::test_a"]


def test_fixture_edit_blocks(tmp_path):
    r = run(tmp_path, conf=CONF.replace("return Api()", "return Api() or 1"))
    assert "def api" in blocking(r)
    assert len(next(iter(r["callers_of_changed"].values()))) == 2


def test_class_method_edit_blocks_and_names_method(tmp_path):
    r = run(tmp_path, conf=CONF.replace("    def post(self, i):\n        return i", "    def post(self, i):\n        return 0"))
    assert "Api.post" in blocking(r) and "Api.get" not in blocking(r)


def test_constant_value_edit_blocks(tmp_path):
    assert "assign LIMIT" in blocking(run(tmp_path, conf=CONF.replace("LIMIT = 5", "LIMIT = 6")))
    assert "assign spec" in blocking(run(tmp_path, t1=T1.replace("SPEC-001", "SPEC-002")))


def test_import_change_blocks(tmp_path):
    assert "import" in blocking(run(tmp_path, t1=T1.replace("from datetime import datetime\n", "from datetime import date as datetime\n")))
    assert "import" in blocking(run(tmp_path, conf=CONF.replace("import re\n", "")))


def test_rebinding_an_existing_name_blocks(tmp_path):
    assert "'helper'" in blocking(run(tmp_path, t1=T1 + "\ndef helper(x):\n    return 0\n"))


def test_other_module_level_statement_blocks(tmp_path):
    b = {"test_x.py": T1 + "\npytestmark = pytest.mark.slow\n"}
    r = run(tmp_path, before_extra=b)
    assert "pytestmark" in blocking(r)


def test_non_py_and_file_set_changes_block(tmp_path):
    assert "notes.txt: file added" in blocking(run(tmp_path, extra={"notes.txt": "x"}))
    assert "file added" in blocking(run(tmp_path, extra={"test_y.py": "def test_y():\n    pass\n"}))
    assert "file removed" in blocking(run(tmp_path, before_extra={"data.json": "{}"}))
    r = run(tmp_path, before_extra={"data.json": "{}"}, extra={"data.json": "[]"})
    assert "non-.py file changed" in blocking(r)


def test_nested_files_are_compared(tmp_path):
    b = mk(tmp_path, "b", {"conftest.py": CONF})
    a = mk(tmp_path, "a", {"conftest.py": CONF})
    (b / "sub").mkdir(); (a / "sub").mkdir()
    (b / "sub" / "test_n.py").write_text("def test_n():\n    assert 1\n")
    (a / "sub" / "test_n.py").write_text("def test_n():\n    assert 2\n")
    assert "sub/test_n.py" in "; ".join(rd.compare(b, a, set())["blocking"])


def test_main_exit_code_and_report(tmp_path):
    b = mk(tmp_path, "b", {"conftest.py": CONF, "test_x.py": T1})
    a = mk(tmp_path, "a", {"conftest.py": CONF, "test_x.py": T1 + '\n@spec\n@pytest.mark.ac("AC5")\ndef test_new():\n    pass\n'})
    out = tmp_path / "d.md"
    assert rd.main([str(b), str(a), "--out", str(out)]) == 0
    assert "0 changed or removed" in out.read_text() and "test_new" in out.read_text()
    shutil.copy(a / "test_x.py", a / "test_x.py.bak")
    assert rd.main([str(b), str(a)]) == 1


def test_appended_duplicate_test_def_blocks_and_is_not_listed_as_added(tmp_path):
    r = run(tmp_path, t1=T1 + "\ndef test_b(api):\n    pass\n")
    assert "'test_b'" in blocking(r) and r["added_tests"] == []


def test_lambda_assignment_shadowing_a_def_blocks(tmp_path):
    assert "'helper'" in blocking(run(tmp_path, t1=T1 + "\nhelper = lambda *a, **k: None\n"))
    assert "'assert_error'" in blocking(run(tmp_path, conf=CONF + "\nassert_error = lambda *a: None\n"))


def test_import_and_other_binders_shadowing_a_def_block(tmp_path):
    assert "'helper'" in blocking(run(tmp_path, t1=T1 + "\nimport helper\n"))
    assert "'helper'" in blocking(run(tmp_path, t1=T1 + "\nfrom os import path as helper\n"))
    assert "'api'" in blocking(run(tmp_path, conf=CONF + "\nfor api in []:\n    pass\n"))
    assert "'helper'" in blocking(run(tmp_path, t1=T1 + "\nwith open('x') as helper:\n    pass\n"))
    assert "'helper'" in blocking(run(tmp_path, t1=T1 + "\nif (helper := 1):\n    pass\n"))


def test_star_import_added_blocks(tmp_path):
    assert "star import" in blocking(run(tmp_path, t1=T1 + "\nfrom os.path import *\n"))


def test_new_names_of_any_kind_stay_non_blocking(tmp_path):
    t1 = T1 + "\nimport json\nNEWC = 1\nfor loopvar in []:\n    pass\nlam = lambda: 1\n"
    assert run(tmp_path, t1=t1)["blocking"] == []


def test_module_level_del_blocks(tmp_path):
    assert "del" in blocking(run(tmp_path, t1=T1 + "\ndel helper\n"))
    assert "del" in blocking(run(tmp_path, t1=T1 + "\nif True:\n    del helper\n"))


def test_del_inside_a_function_body_is_not_module_scope(tmp_path):
    t1 = T1 + "\ndef new_helper():\n    d = {1: 2}\n    del d[1]\n"
    assert run(tmp_path, t1=t1)["blocking"] == []


def test_match_statement_blocks_and_captures_count(tmp_path):
    t1 = T1 + "\nmatch 1:\n    case helper:\n        pass\n"
    b = blocking(run(tmp_path, t1=t1))
    assert "match" in b and "'helper'" in b
    for pat in ("[*helper]", "{'k': 1, **helper}", "(1 as helper)"):
        assert "'helper'" in blocking(run(tmp_path, t1=T1 + f"\nmatch 1:\n    case {pat}:\n        pass\n"))


def test_del_or_match_already_in_before_file_is_tolerated(tmp_path):
    extra = "\nx = 1\ndel x\n"
    r = run(tmp_path, t1=T1 + extra, before_extra={"test_x.py": T1 + extra})
    assert r["blocking"] == []


def test_new_global_statement_blocks(tmp_path):
    t1 = T1 + "\ndef sneaky():\n    global LIMIT_X\n    LIMIT_X = None\n"
    assert "global/nonlocal" in blocking(run(tmp_path, t1=t1))
    t2 = T1 + "\ndef outer():\n    v = 1\n    def inner():\n        nonlocal v\n        v = 2\n"
    assert "global/nonlocal" in blocking(run(tmp_path, t1=t2))


def test_new_dynamic_namespace_references_block(tmp_path):
    for src in ("globals()['helper'] = None", "vars()['x'] = 1", "exec('helper = 0')", "eval('1')",
                "setattr(__import__('sys'), 'x', 1)", "import importlib", "import sys\nsys.modules['x'] = 1",
                "from sys import modules", "x = helper.__dict__", "compile('1', 'f', 'eval')",
                "delattr(object, 'x')", "locals()", "__builtins__"):
        assert "dynamic" in blocking(run(tmp_path, t1=T1 + "\n" + src + "\n")), src


def test_dynamic_reference_already_in_before_file_is_tolerated(tmp_path):
    extra = "\nx = vars()\n"
    r = run(tmp_path, t1=T1 + extra, before_extra={"test_x.py": T1 + extra})
    assert r["blocking"] == []
    assert "dynamic" in blocking(run(tmp_path, t1=T1 + extra + "y = vars()\n", before_extra={"test_x.py": T1 + extra}))


def test_control_plain_new_test_still_passes(tmp_path):
    t1 = T1 + '\n@spec\n@pytest.mark.ac("AC5")\ndef test_plain(api):\n    d = {1: 2}\n    del d[1]\n    assert api.get(1) == 1\n'
    r = run(tmp_path, t1=t1)
    assert r["blocking"] == [] and len(r["added_tests"]) == 1
