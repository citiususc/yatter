from pathlib import Path

from conformance.cases import check_translation


def test_yarrrmltc_rml_rmlstc0003(caplog, monkeypatch):
    check_translation(Path(__file__).parent, caplog, monkeypatch)
