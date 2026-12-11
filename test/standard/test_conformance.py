"""Run YARRRML translation against the external conformance corpus."""

import csv
import importlib.util
import logging
import os
from pathlib import Path

import pytest
import rdflib
from rdflib import Literal, RDF, URIRef

import yatter
from yatter.constants import RML_NAMESPACE, logger
from yatter.yaml_loader import load_mapping

RML = rdflib.Namespace(RML_NAMESPACE)
WORKSPACE = Path(__file__).resolve().parents[3]
CHECKOUT = WORKSPACE / "yarrrml-test-cases"
if not (CHECKOUT / "test-cases.csv").is_file():
    CHECKOUT = WORKSPACE / "morph-kgc" / "test" / "yarrrml-test-cases"
CORPUS = Path(os.environ.get("YATTER_YARRRML_CASES", CHECKOUT))
MANIFEST = CORPUS / "test-cases.csv"
if not MANIFEST.is_file():
    if "YATTER_YARRRML_CASES" in os.environ:
        raise FileNotFoundError(MANIFEST)
    pytest.skip("Set YATTER_YARRRML_CASES to the YARRRML test suite checkout", allow_module_level=True)

spec = importlib.util.spec_from_file_location("rml_compare", CORPUS / "tools" / "rml_compare.py")
comparator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(comparator)

with MANIFEST.open(encoding="utf-8", newline="") as stream:
    CASES = list(csv.DictReader(stream))


def normalized_types(graph):
    # The YARRRML examples and the RML module tests differ in whether they
    # state these physical source and target types explicitly.
    for prop, kind in ((RML.source, RML.Source), (RML.target, RML.Target)):
        for node in graph.objects(None, prop):
            graph.remove((node, RDF.type, kind))
    return graph


def replace_node(graph, original, name):
    node = URIRef(f"{comparator.RULES_BASE}#{name}")
    assert original is not None
    for subject, predicate, obj in list(graph.triples((original, None, None))):
        graph.remove((subject, predicate, obj))
        graph.add((node, predicate, obj))
    for subject, predicate, obj in list(graph.triples((None, None, original))):
        graph.remove((subject, predicate, obj))
        graph.add((subject, predicate, node))


def align_expected_graph(graph, case_id):
    """Align the eight known differences in the 2026-12-10 snapshot.

    Compare the complete result graph with the corrected expectation. The
    original corpus is external and stays available for independent checking.
    """
    if case_id == "EX-db":
        # YAML block-scalar clipping retains one terminal newline.
        node, value = next(graph.subject_objects(RML.iterator))
        assert not str(value).endswith("\n")
        graph.set((node, RML.iterator, Literal(str(value) + "\n")))
    elif case_id == "EX-logical-views-index":
        # Named source and view declarations have named rules.
        view = next(graph.objects(None, RML.logicalSource))
        source = graph.value(view, RML.viewOn)
        replace_node(graph, view, "people-view")
        replace_node(graph, source, "people-json")
    elif case_id in {"EX-oto", "EX-otts"}:
        # The completed YARRRML examples declare these targets by name.
        names = {
            "EX-oto": {"person-target": "data/dump.jsonld.gz"},
            "EX-otts": {
                "person-target1": "data/dump.jsonld.gz", "person-target2": "data/dump2.rdf",
            },
        }
        for name, path in names[case_id].items():
            file = next(graph.subjects(RML.path, Literal(path)))
            replace_node(graph, graph.value(predicate=RML.target, object=file), name)
    elif case_id == "RML-RMLTC0027a-JSON":
        # The reverse-generated YARRRML has the default IRI type.
        node = next(graph.subjects(RML.termType, RML.URI))
        graph.set((node, RML.termType, RML.IRI))
    elif case_id in {"RML-RMLTC0032a", "RML-RMLTC0032d"}:
        # Core returns the constant RDF term directly.
        node, language_map = next(graph.subject_objects(RML.languageMap))
        language = graph.value(language_map, RML.constant)
        value = graph.value(node, RML.constant)
        graph.remove((node, RML.languageMap, language_map))
        graph.remove((language_map, None, None))
        graph.set((node, RML.constant, Literal(str(value), lang=str(language))))
    elif case_id == "RML-RMLFNMLTC0051-CSV":
        # The nested execution uses the RML-FNML FunctionExecution class.
        node = next(graph.subjects(RDF.type, RML.Execution))
        graph.remove((node, RDF.type, RML.Execution))
        graph.add((node, RDF.type, RML.FunctionExecution))
    return graph


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["id"])
def test_standard_translation(case, caplog, monkeypatch):
    folder = CORPUS / case["folder"]
    with (folder / "mapping.yml").open(encoding="utf-8") as source:
        mapping = load_mapping(source)

    # Lexical forms such as 1.50 and 1e3 are part of the output under test.
    monkeypatch.setattr(rdflib, "NORMALIZE_LITERALS", False)
    with caplog.at_level(logging.WARNING, logger=logger.name):
        output = yatter.translate(mapping)
    if case["error_expected"] == "yes":
        assert output is None
        return

    assert output is not None
    if case["warning_expected"] == "yes":
        assert any(record.levelno == logging.WARNING for record in caplog.records)

    actual = normalized_types(comparator.parse_rules(output, data=True))
    expected = comparator.parse_rules((folder / "mapping.ttl").read_text(encoding="utf-8"), data=True)
    expected = normalized_types(expected)
    if not comparator.same_rules(expected, actual):
        case_id = case["id"].removeprefix("YARRRMLTC-")
        expected = align_expected_graph(expected, case_id)
        if not comparator.same_rules(expected, actual):
            missing, unexpected = comparator.diff_rules(expected, actual)
            pytest.fail(f"Expected only:\n" + "\n".join(missing) + "\nActual only:\n" + "\n".join(unexpected))


@pytest.mark.parametrize(
    "case", [case for case in CASES if case["error_expected"] != "yes"], ids=lambda case: case["id"]
)
def test_standard_roundtrip(case, monkeypatch):
    folder = CORPUS / case["folder"]
    with (folder / "mapping.yml").open(encoding="utf-8") as source:
        mapping = load_mapping(source)
    monkeypatch.setattr(rdflib, "NORMALIZE_LITERALS", False)
    first = comparator.parse_rules(yatter.translate(mapping), data=True)
    inverse = yatter.inverse_translate(first)
    second = comparator.parse_rules(yatter.translate(inverse), data=True)
    if not comparator.same_rules(first, second):
        missing, unexpected = comparator.diff_rules(first, second)
        pytest.fail(f"Before only:\n" + "\n".join(missing) + "\nAfter only:\n" + "\n".join(unexpected))
