from pathlib import Path

from conformance.cases import check_translation


def test_yarrrmltc_rml_rmltc0006a_json(caplog, monkeypatch):
    check_translation(Path(__file__).parent, caplog, monkeypatch)
