from pathlib import Path

from rdflib import Graph

import yatter
from yatter.constants import RML


def test_yarrrml_fnml_tc_0002():
    directory = Path(__file__).parent
    actual = yatter.translate(yatter.load_mapping(directory / "mapping.yml"))

    assert actual == (directory / "mapping.ttl").read_text(encoding="utf-8")
    graph = Graph().parse(data=actual, format="turtle")
    assert list(graph.objects(None, RML.functionExecution))
