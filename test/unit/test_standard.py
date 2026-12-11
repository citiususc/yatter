from rdflib import Graph, RDF, URIRef

import yatter
from yatter.cli import main
from yatter.constants import RML


def test_inverse_predicate_groups_original_subjects_by_source():
    mapping = {
        "mappings": {
            "people": {
                "sources": "people.csv~csv",
                "subjects": ["ex:person/$(id)", "ex:worker/$(id)"],
                "po": [{"inversepredicates": "ex:knownBy", "objects": "ex:friend/$(friend)~iri"}],
            },
        },
    }
    rules = yatter.translate(mapping)
    graph = Graph().parse(data=rules, format="turtle", publicID="http://example.test/mapping.ttl")
    inverse = URIRef("http://example.test/mapping.ttl#people_inverse_0")
    assert set(graph.subjects(RDF.type, RML.TriplesMap)) == {
        inverse,
        URIRef("http://example.test/mapping.ttl#people_0"),
        URIRef("http://example.test/mapping.ttl#people_1"),
    }
    pom = graph.value(inverse, RML.predicateObjectMap)
    assert len(set(graph.objects(pom, RML.objectMap))) == 2


def test_cli_preserves_yaml_number_spelling(tmp_path, monkeypatch):
    source = tmp_path / "input.yml"
    target = tmp_path / "output.ttl"
    source.write_text("mappings: {m: {s: 'ex:s', po: [[ex:value, 1.50]]}}", encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["yatter", "-i", str(source), "-o", str(target)])

    assert main() == 0
    assert '"1.50"^^xsd:double' in target.read_text(encoding="utf-8")


def test_cli_resolves_jelly_rule_iris_relative_to_output(tmp_path, monkeypatch):
    source = tmp_path / "input.yml"
    target = tmp_path / "output.jelly"
    source.write_text("mappings: {m: {s: 'ex:s'}}", encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["yatter", "-i", str(source), "-o", str(target)])

    assert main() == 0
    graph = Graph().parse(target, format="jelly")
    assert list(graph.subjects(RDF.type, RML.TriplesMap)) == [URIRef(target.as_uri() + "#m")]
