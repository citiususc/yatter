"""Integration between the local YARRRML fixtures, Yatter and the upstream comparator."""

import csv
import logging
from pathlib import Path

import pytest
import rdflib

import yatter
from yatter.constants import logger

from . import rml_compare

ROOT = Path(__file__).parent
with (ROOT / "test-cases.csv").open(encoding="utf-8", newline="") as stream:
    CASES = {case["id"]: case for case in csv.DictReader(stream)}

WARNING_TEXT = {
    "YARRRMLTC-DS-039": "Ignoring YAML null in nullValues",
    "YARRRMLTC-DS-043": "Unknown database type",
    "YARRRMLTC-TGT-048": "N-Quads requires UTF-8",
    "YARRRMLTC-TGT-049": "Appending to a jsonld target",
    "YARRRMLTC-MAP-003": "uses references without a source",
    "YARRRMLTC-SC-027": "shortcut are present",
    "YARRRMLTC-CONF-003": "document has no mappings",
    "YARRRMLTC-CONF-004": "Ignoring unknown YARRRML key 'objectz'",
}


def read_mapping(folder):
    with (folder / "mapping.yml").open(encoding="utf-8") as stream:
        return yatter.load_mapping(stream)


def check_rules(expected, actual):
    if not rml_compare.same_rules(expected, actual):
        missing, unexpected = rml_compare.diff_rules(expected, actual)
        pytest.fail(
            "Missing triples:\n" + "\n".join(missing)
            + "\nUnexpected triples:\n" + "\n".join(unexpected),
            pytrace=False,
        )


def check_translation(folder, caplog, monkeypatch):
    case = CASES[folder.name]
    monkeypatch.setattr(rdflib, "NORMALIZE_LITERALS", False)
    with caplog.at_level(logging.WARNING, logger=logger.name):
        output = yatter.translate(read_mapping(folder))

    if case["error_expected"] == "yes":
        assert output is None
        assert any(record.levelno >= logging.ERROR for record in caplog.records)
        return

    assert output is not None
    if case["warning_expected"] == "yes":
        assert any(
            record.levelno == logging.WARNING and WARNING_TEXT[folder.name] in record.getMessage()
            for record in caplog.records
        )

    actual = rml_compare.parse_rules(output, data=True)
    original = rml_compare.parse_rules((folder / "mapping.ttl").read_text(encoding="utf-8"), data=True)
    correction = folder / "mapping.spec.ttl"
    if correction.is_file():
        expected = rml_compare.parse_rules(correction.read_text(encoding="utf-8"), data=True)
        assert not rml_compare.same_rules(original, expected)
        check_rules(expected, actual)
    else:
        check_rules(original, actual)
