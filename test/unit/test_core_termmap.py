from pathlib import Path

import pytest
from rdflib import Graph, Literal

import yatter
from yatter.cli import main
from yatter.constants import RML, RML_NAMESPACE, RML_URI, R2RML_COLUMN, R2RML_NAMESPACE


CASE = Path(__file__).parents[1] / "rml-core/YARRRML-CORE-TC-0001"
REMOVED_FORMATS = ["RML-OLD", "RML-COMPAT"]


def test_core_termmap_format():
    mapping = yatter.load_mapping(CASE / "mapping.yml")
    translated = yatter.translate(mapping)
    assert 'rml:subjectMap [\n\t\trml:template "http://example.com/{Name}"' in translated
    assert 'rml:objectMap [\n\t\t\trml:reference "Name"' in translated

    graph = Graph().parse(data=translated, format="turtle")
    assert Literal("http://example.com/{Name}") in graph.objects(None, RML.template)
    assert Literal("Name") in graph.objects(None, RML.reference)


def test_vocabulary_constants_are_full_iris():
    assert str(RML.FilePath) == "http://w3id.org/rml/FilePath"
    assert str(RML.functionExecution) == "http://w3id.org/rml/functionExecution"
    assert str(RML.inputValueMap) == "http://w3id.org/rml/inputValueMap"
    assert RML_URI == RML_NAMESPACE
    assert R2RML_COLUMN == R2RML_NAMESPACE + "column"


@pytest.mark.parametrize("profile", [*REMOVED_FORMATS, "http://semweb.mmlab.be/ns/rml#", "unknown"])
def test_unknown_format_is_rejected(profile):
    with pytest.raises(ValueError, match="Unknown mapping format"):
        yatter.translate({}, mapping_format=profile)
    with pytest.raises(ValueError, match="Unknown mapping format"):
        yatter.inverse_translate(Graph(), mapping_format=profile)


def test_uri_constant_selects_rml():
    mapping = yatter.load_mapping(CASE / "mapping.yml")
    translated = yatter.translate(mapping, RML_NAMESPACE)
    assert translated == yatter.translate(mapping)
    graph = Graph().parse(data=translated, format="turtle")
    assert next(graph.subjects(RML.logicalSource))
    assert yatter.inverse_translate(graph, RML_NAMESPACE)["mappings"]


@pytest.mark.parametrize("profile", [None, "RML"])
def test_cli_rml(profile, tmp_path, monkeypatch):
    output = tmp_path / "output.ttl"
    args = ["yatter", "-i", str(CASE / "mapping.yml"), "-o", str(output)]
    if profile:
        args += ["-f", profile]
    monkeypatch.setattr("sys.argv", args)

    assert main() == 0
    assert output.read_text() == (CASE / "mapping.ttl").read_text()
    Graph().parse(output, format="turtle")


@pytest.mark.parametrize("profile", [*REMOVED_FORMATS, "RML-CORE"])
def test_cli_rejects_unknown_profile(profile, monkeypatch):
    monkeypatch.setattr("sys.argv", ["yatter", "-f", profile])
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2
