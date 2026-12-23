"""Structural checks on the spec folders, the API contract and the gate/adjudication docs."""
import os
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SPECS = REPO / "specs"
CONTRACT = REPO / "skeleton" / "contracts" / "api.md"
CLSDD_REPO = Path(os.environ.get("CLSDD_REPO", r"C:\Workspaces\CD-SDD"))
sys.path.insert(0, str(CLSDD_REPO / "tools"))

try:
    from cl_sdd import spec as clspec  # noqa: E402
except ModuleNotFoundError:
    pytest.skip("cl_sdd tooling (framework v1.4) not available; set CLSDD_REPO to a checkout containing tools/cl_sdd", allow_module_level=True)

TIER1 = "Tier 1 (Regulated / High Blast Radius)"
TIER2 = "Tier 2 (Standard Business Logic)"

# spec id -> (tier, work type, feature area, contract paths as seen in a service workspace)
EXPECTED = {
    "SPEC-001": (TIER2, "New Feature", "expenses", ["contracts/api.md"]),
    "SPEC-002": (TIER1, "New Feature", "approvals",
                 ["contracts/api.md", "contracts/SPEC-002-delta.md"]),
    "SPEC-003": (TIER1, "Legacy Characterization", "expenses",
                 ["contracts/api.md", "contracts/SPEC-002-delta.md"]),
    "SPEC-004": (TIER1, "Enhancement", "approvals",
                 ["contracts/api.md", "contracts/SPEC-002-delta.md",
                  "contracts/SPEC-004-delta.md"]),
}

# Workspace contract path -> where its source lives in this repo.
CONTRACT_SOURCES = {
    "contracts/api.md": CONTRACT,
    "contracts/SPEC-002-delta.md": SPECS / "SPEC-002" / "contract-delta.md",
    "contracts/SPEC-004-delta.md": SPECS / "SPEC-004" / "contract-delta.md",
}

BANNED = re.compile(r"referee|baseline|showcase|experiment|\barms?\b|\bAI\b|claude|sonnet"
                    r"|cl-sdd|agent", re.IGNORECASE)


def _spec_texts():
    files = sorted(SPECS.rglob("*.md")) + [CONTRACT]
    assert len(files) > 1
    return files


@pytest.mark.parametrize("spec_id", sorted(EXPECTED))
def test_spec_parses_with_expected_fields(spec_id):
    tier, work_type, area, contracts = EXPECTED[spec_id]
    s = clspec.load_spec(REPO, spec_id)
    assert 1 <= len(s.acs) <= 7
    assert s.acs == [f"AC{i}" for i in range(1, len(s.acs) + 1)]
    assert s.tier == tier
    assert s.work_type == work_type
    assert s.area == area
    assert s.adrs == []
    assert s.manifest_globs == ["app/**"]
    fields = clspec._fields((s.dir / clspec.APPENDIX_B).read_text(encoding="utf-8"))
    listed = [p.strip() for p in fields["Interface Contracts"].replace("`", "").split(",")]
    assert listed == contracts
    assert "contracts/api.md" in listed
    for p in listed:
        assert CONTRACT_SOURCES[p].is_file(), p
    for letter in "ABCD":
        assert list(s.dir.glob(f"Appendix-{letter}-*.md")), letter


def test_no_banned_words():
    for f in _spec_texts():
        text = f.read_text(encoding="utf-8")
        m = BANNED.search(text)
        assert m is None, f"{f}: {m.group(0)!r}"


def test_shared_contract_holds_no_later_scope():
    text = CONTRACT.read_text(encoding="utf-8")
    assert "TODO" not in text
    for needle in ("X-User-Id", "GET /health", "POST /expenses", "GET /expenses",
                   "python -m app --port", "seed/org.json", "fx_to_usd", "422", "401", "404"):
        assert needle in text, needle
    for later in ("/approve", "/reject", "/approvals", "two_level", "threshold",
                  "escalat", "current_approver", "approval_limit_usd"):
        assert later.lower() not in text.lower(), later


def test_spec_001_holds_no_later_scope():
    for f in (SPECS / "SPEC-001").glob("*.md"):
        text = f.read_text(encoding="utf-8").lower()
        for later in ("/approve", "/reject", "/approvals", "two_level", "escalat"):
            assert later not in text, (f.name, later)


def test_spec_002_and_003_hold_no_spec_004_scope():
    for sid in ("SPEC-002", "SPEC-003"):
        for f in (SPECS / sid).glob("*.md"):
            text = f.read_text(encoding="utf-8").lower()
            for later in ("two_level", "threshold", "first_approval", "approvals_required"):
                assert later not in text, (sid, f.name, later)


def test_gate_1_table_records_approval_per_spec():
    text = (REPO / "docs" / "gates" / "gate-1.md").read_text(encoding="utf-8")
    rows = [l for l in text.splitlines() if l.startswith("| SPEC-")]
    assert [r.split("|")[1].strip() for r in rows] == sorted(EXPECTED)
    for r in rows:
        cells = [c.strip() for c in r.strip().strip("|").split("|")]
        assert len(cells) == 5
        assert cells[2] == "Approved", r
        assert cells[3], r  # signer
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", cells[4]), r


def test_adjudication_rules():
    text = (REPO / "docs" / "adjudication-rules.md").read_text(encoding="utf-8")
    for needle in ("S1", "S2", "S3", "real defect", "test error", "spec ambiguity",
                   "defect id", "fails to start", "both builds", "before any run"):
        assert needle.lower() in text.lower(), needle


def test_no_test_tagging_rule_in_specs():
    tag = re.compile(r"SPEC-\d{3}-AC")
    for f in _spec_texts():
        m = tag.search(f.read_text(encoding="utf-8"))
        assert m is None, f"{f}: {m.group(0)!r}"
