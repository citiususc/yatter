"""Verify the bundled fixtures and their pytest modules against the pinned manifest."""

from collections import Counter
import csv
from hashlib import sha256

from .cases import CASES, ROOT, WARNING_TEXT


def test_manifest_inventory():
    manifest = ROOT / "test-cases.csv"
    assert sha256(manifest.read_bytes()).hexdigest() == "a03c2747a45d745b52e4a636d19153785dd8e9ed39d11908a2854b9b01623cce"
    assert sha256((ROOT / "rml_compare.py").read_bytes()).hexdigest() == "90dc9664438c8d3d53c3a8ea94303ddc04b7441304c37402fe0441e0bdc46c39"
    with manifest.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))

    assert len(rows) == len(CASES) == 727
    assert Counter(row["section"] for row in rows) == {
        "yarrrml-compliance": 385, "spec-examples": 82, "rml-coverage": 260,
    }
    assert sum(row["error_expected"] == "yes" for row in rows) == 55
    assert sum(row["warning_expected"] == "yes" for row in rows) == 8
    assert set(WARNING_TEXT) == {row["id"] for row in rows if row["warning_expected"] == "yes"}

    modules = list(ROOT.glob("*/YARRRMLTC-*/test_*.py"))
    assert Counter((module.parent.parent.name, module.parent.name) for module in modules) == Counter(
        (row["section"], row["id"]) for row in rows
    )
    for module in modules:
        folder = module.parent
        assert (folder / "mapping.yml").is_file()
        assert (folder / "mapping.ttl").is_file() == (CASES[folder.name]["error_expected"] != "yes")

    with (ROOT / "fixture-differences.csv").open(encoding="utf-8", newline="") as stream:
        differences = list(csv.DictReader(stream))
    assert Counter(row["id"] for row in differences) == Counter(
        fixture.parent.name for fixture in ROOT.glob("*/*/mapping.spec.ttl")
    )
    assert all(row["normative_section"] and row["difference_from_upstream"] for row in differences)
