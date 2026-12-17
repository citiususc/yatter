from pathlib import Path

from rdflib import Graph, Literal, URIRef

import yatter
from yatter.constants import FORMATS_NAMESPACE, RML


def test_yarrrml_io_tc_0004():
    directory = Path(__file__).parent
    actual = yatter.translate(yatter.load_mapping(directory / "mapping.yml"))

    assert actual == (directory / "mapping.ttl").read_text()
    graph = Graph().parse(data=actual, format="turtle")
    owner = next(graph.objects(None, RML.subjectMap))
    target = graph.value(owner, RML.logicalTarget)
    assert graph.value(target, RML.serialization) == URIRef(FORMATS_NAMESPACE + "Turtle")
    destination = graph.value(target, RML.target)
    assert graph.value(destination, RML.path) == Literal("data/dump.ttl.gz")
    assert graph.value(destination, RML.compression) == RML.gzip
