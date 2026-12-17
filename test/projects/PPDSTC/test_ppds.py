__author__ = "David Chaves-Fraga"
__credits__ = ["David Chaves-Fraga"]

__license__ = "Apache-2.0"
__maintainer__ = "David Chaves-Fraga"
__email__ = "david.chaves@upm.es"

from pathlib import Path

from rdflib import Graph

import yatter


def test_yarrrml_ppds():
    directory = Path(__file__).parent
    actual = yatter.translate(yatter.load_mapping(directory / "mapping.yml"))

    assert actual == (directory / "mapping.ttl").read_text()
    Graph().parse(data=actual, format="turtle")
