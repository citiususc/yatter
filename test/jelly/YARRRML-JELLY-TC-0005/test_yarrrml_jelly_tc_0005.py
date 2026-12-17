from pathlib import Path

import pytest
from rdflib import Graph

pytest.importorskip("pyjelly")

from yatter.cli import main


def test_write_results_roundtrip_to_ttl(tmp_path, monkeypatch):
    directory = Path(__file__).parent
    source = directory / "jelly_mapping_test_yml.yml"
    output = tmp_path / "output_mapping.ttl"
    monkeypatch.setattr("sys.argv", ["yatter", "-i", str(source), "-o", str(output)])

    assert main() == 0
    expected = directory / "jelly_mapping_test_ttl.ttl"
    assert output.read_text(encoding="utf-8") == expected.read_text(encoding="utf-8")
    Graph().parse(output, format="turtle")
