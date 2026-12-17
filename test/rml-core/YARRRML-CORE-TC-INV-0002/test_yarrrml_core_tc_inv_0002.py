from pathlib import Path

from deepdiff import DeepDiff
from rdflib import Graph

import yatter


def test_yarrrml_core_tc_inv_0002():
    directory = Path(__file__).parent
    graph = Graph().parse(directory / "mapping.ttl", format="turtle")
    expected = yatter.load_mapping(directory / "mapping.yml")

    actual = yatter.inverse_translate(graph)

    assert not DeepDiff(expected["mappings"], actual["mappings"], ignore_order=True)

    assert yatter.translate(expected) == (directory / "expected.ttl").read_text()
