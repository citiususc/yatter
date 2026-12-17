"""Verify the public inverse translation on the RML produced by each positive case."""

import pytest
import rdflib

import yatter

from .cases import CASES, ROOT, check_rules, read_mapping
from .rml_compare import parse_rules


@pytest.mark.parametrize(
    "case_id", [case_id for case_id, row in CASES.items() if row["error_expected"] == "no"]
)
def test_rml_roundtrip(case_id, monkeypatch):
    folder = ROOT / CASES[case_id]["section"] / case_id
    monkeypatch.setattr(rdflib, "NORMALIZE_LITERALS", False)
    first = parse_rules(yatter.translate(read_mapping(folder)), data=True)
    inverse = yatter.inverse_translate(first)
    second = parse_rules(yatter.translate(inverse), data=True)
    check_rules(first, second)
