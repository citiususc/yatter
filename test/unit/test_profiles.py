from pathlib import Path
import subprocess
import sys

import pytest
from rdflib import Graph, Namespace

import yatter

R2RML = Namespace(yatter.R2RML_NAMESPACE)
RML = Namespace(yatter.RML_NAMESPACE)
R2RML_SOURCE = (
    Path(__file__).parents[1] / "r2rml" / "YARRRML-R2RML-TC-0001" / "mapping.yml"
)


@pytest.mark.parametrize("old", ["RML-OLD", "http://semweb.mmlab.be/ns/rml#"])
def test_removed_profile_is_rejected(old, tmp_path):
    with pytest.raises(ValueError, match="Unknown mapping format"):
        yatter.translate({}, old)
    for inverse in (yatter.inverse_translate, yatter.inverse_translation):
        with pytest.raises(ValueError, match="Unknown mapping format"):
            inverse(Graph(), old)
    for source, target in (
        (R2RML_SOURCE, tmp_path / "output.ttl"),
        (R2RML_SOURCE.with_suffix(".ttl"), tmp_path / "output.yml"),
    ):
        process = subprocess.run(
            [sys.executable, "-m", "yatter", "-i", str(source), "-o", str(target), "-f", old],
            capture_output=True, text=True,
        )
        assert process.returncode == 2
        assert "invalid choice" in process.stderr
        assert not target.exists()


def test_r2rml_cli_roundtrip(tmp_path):
    turtle = tmp_path / "mapping.ttl"
    yaml = tmp_path / "mapping.yml"
    for src, dst in ((R2RML_SOURCE, turtle), (turtle, yaml)):
        process = subprocess.run(
            [sys.executable, "-m", "yatter", "-i", str(src), "-o", str(dst), "-f", "R2RML"],
            capture_output=True, text=True,
        )
        assert process.returncode == 0, process.stderr
    graph = Graph().parse(turtle, format="turtle")
    assert list(graph.objects(None, R2RML.logicalTable))
    assert yatter.load_mapping(yaml)["mappings"]


def test_default_profile_uses_current_rml(tmp_path):
    source = tmp_path / "mapping.yml"
    source.write_text("mappings: {person: {sources: people.csv~csv, s: 'https://example.org/$(id)'}}")
    mapping = yatter.load_mapping(source)
    default = yatter.translate(mapping)
    assert default == yatter.translate(mapping, yatter.RML_NAMESPACE)
    graph = Graph().parse(data=default, format="turtle")
    assert list(graph.objects(None, RML.logicalSource))
    assert yatter.inverse_translate(graph) == yatter.inverse_translate(graph, yatter.RML_NAMESPACE)
