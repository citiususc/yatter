from pathlib import Path

from conformance.cases import check_translation


def test_yarrrmltc_rml_rmlioregtc0004r(caplog, monkeypatch):
    check_translation(Path(__file__).parent, caplog, monkeypatch)
