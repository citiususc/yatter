from pathlib import Path

import pytest
from rdflib import Graph
from rdflib.compare import isomorphic

import yatter

pytest.importorskip("pyjelly")

from yatter.cli import main


def test_write_results_roundtrip_to_yaml(tmp_path, monkeypatch):
    directory = Path(__file__).parent
    source = directory / "jelly_mapping_test_jelly.jelly"
    output = tmp_path / "output_mapping.yml"
    monkeypatch.setattr("sys.argv", ["yatter", "-i", str(source), "-o", str(output)])

    assert main() == 0
    translated = yatter.translate(yatter.load_mapping(output))
    result = Graph().parse(data=translated, format="turtle")
    original = Graph().parse(source, format="jelly")
    assert isomorphic(result, original)
