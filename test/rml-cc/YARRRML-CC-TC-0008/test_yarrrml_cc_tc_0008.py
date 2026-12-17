from pathlib import Path

from rdflib import Graph, Namespace, RDF
from rdflib.compare import isomorphic

import yatter


def test_yarrrml_cc_tc_0008():
    directory = Path(__file__).parent
    with (directory / "mapping.yml").open(encoding="utf-8") as source:
        mapping = yatter.load_mapping(source)
    actual = yatter.translate(mapping)
    expected = (directory / "mapping.ttl").read_text(encoding="utf-8")

    assert actual == expected
    assert isomorphic(
        Graph().parse(data=actual, format="turtle"),
        Graph().parse(data=expected, format="turtle"),
    )
    assert list(Graph().parse(data=actual, format="turtle").triples((None, Namespace("http://w3id.org/rml/").gather, None)))
