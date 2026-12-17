from pathlib import Path

import pytest
from rdflib import Graph
from rdflib.compare import isomorphic

pytest.importorskip("pyjelly")

from yatter.cli import main


def test_write_results_roundtrip_to_jelly(tmp_path, monkeypatch):
    directory = Path(__file__).parent
    source = directory / "jelly_mapping_test_yml.yml"
    output = tmp_path / "output_mapping.jelly"
    monkeypatch.setattr("sys.argv", ["yatter", "-i", str(source), "-o", str(output)])

    assert main() == 0
    translated = Graph().parse(output, format="jelly")
    expected = Graph().parse(directory / "jelly_mapping_test_jelly.jelly", format="jelly")
    assert isomorphic(translated, expected)
