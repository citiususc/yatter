from pathlib import Path

from rdflib import Graph, Literal, Namespace

import yatter
from yatter.constants import RML


EX = Namespace("http://example.com/")


def test_yarrrml_fnml_tc_0012():
    directory = Path(__file__).parent
    actual = yatter.translate(yatter.load_mapping(directory / "mapping.yml"))

    assert actual == (directory / "mapping.ttl").read_text(encoding="utf-8")
    graph = Graph().parse(data=actual, format="turtle")
    object_map = next(graph.objects(None, RML.objectMap))
    outer = graph.value(object_map, RML.functionExecution)
    assert graph.value(outer, RML.function) == EX.outer

    inputs = {graph.value(node, RML.parameter): node for node in graph.objects(outer, RML.input)}
    assert set(inputs) == {EX.first, EX.second}
    for parameter, name, reference in (
        (EX.first, EX.left, "left"),
        (EX.second, EX.right, "right"),
    ):
        value = graph.value(inputs[parameter], RML.inputValueMap)
        nested = graph.value(value, RML.functionExecution)
        assert graph.value(nested, RML.function) == name
        nested_input = graph.value(nested, RML.input)
        assert graph.value(nested_input, RML.parameter) == EX.input
        nested_value = graph.value(nested_input, RML.inputValueMap)
        assert graph.value(nested_value, RML.reference) == Literal(reference)
