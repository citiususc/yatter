from pathlib import Path

from conformance.cases import check_translation


def test_yarrrmltc_rml_rmllvtc0001c(caplog, monkeypatch):
    check_translation(Path(__file__).parent, caplog, monkeypatch)
