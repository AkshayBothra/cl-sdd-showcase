from harness import referee_diff as rd

BASE = '''
import pytest
def helper(x):
    return x
def assert_error(body):
    assert set(body.keys()) == {"error"}
    assert "error" in body
@pytest.mark.spec("SPEC-001")
def test_a():
    """doc a"""
    assert helper(1) == 1
def test_b():
    """doc b"""
    assert True
'''


def run(tmp_path, before, after, allow=()):
    b, a = tmp_path / "b", tmp_path / "a"
    b.mkdir(exist_ok=True); a.mkdir(exist_ok=True)
    (b / "conftest.py").write_text(before); (a / "conftest.py").write_text(after)
    return rd.compare(b, a, set(allow))


def test_identical_and_additions_ok(tmp_path):
    r = run(tmp_path, BASE, BASE + '\n@pytest.mark.spec("SPEC-002")\n@pytest.mark.ac("AC5")\ndef test_new():\n    pass\n')
    assert not r["changed_tests"] and not r["removed_tests"]
    assert r["added"][0]["id"] == "conftest.py::test_new" and r["added"][0]["ac"] == ["AC5"]


def test_allowed_edits(tmp_path):
    after = BASE.replace('    assert set(body.keys()) == {"error"}\n', "").replace("doc b", "other doc")
    r = run(tmp_path, BASE, after, allow=["test_b"])
    assert not r["changed_tests"] and len(r["allowed"]) == 2


def test_other_changes_are_blocking(tmp_path):
    after = BASE.replace("assert True", "assert 1 == 1")
    assert run(tmp_path, BASE, after, allow=["test_b"])["changed_tests"] == ["conftest.py::test_b"]
    assert run(tmp_path, BASE, BASE.replace("doc b", "x"))["changed_tests"]  # docstring not allowed
    assert run(tmp_path, BASE, BASE.replace('@pytest.mark.spec("SPEC-001")', ""))["changed_tests"]
    assert run(tmp_path, BASE, BASE.replace("def test_b", "def test_c"))["removed_tests"]


def test_f5_docstring_allowance_does_not_cover_logic(tmp_path):
    after = BASE.replace("doc b", "new").replace("assert True", "assert False")
    assert run(tmp_path, BASE, after, allow=["test_b"])["changed_tests"]


def test_assert_error_other_edit_not_allowed(tmp_path):
    after = BASE.replace('    assert "error" in body\n', "")
    assert "conftest.py::assert_error" in run(tmp_path, BASE, after)["helpers_changed"]
    after2 = BASE.replace('    assert set(body.keys()) == {"error"}\n', "").replace('"error" in body', '"x" in body')
    assert "conftest.py::assert_error" in run(tmp_path, BASE, after2)["helpers_changed"]


def test_added_markers_resolve_module_aliases(tmp_path):
    base = 'import pytest\nspec = pytest.mark.spec("SPEC-002")\n'
    r = run(tmp_path, base, base + '@spec\n@pytest.mark.ac("AC5")\n@pytest.mark.superseded_by("SPEC-004")\ndef test_n():\n    pass\n')
    assert r["added"][0]["spec"] == ["SPEC-002"] and r["added"][0]["superseded_by"] == ["SPEC-004"]
