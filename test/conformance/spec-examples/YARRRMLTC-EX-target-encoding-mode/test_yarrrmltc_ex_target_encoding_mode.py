from pathlib import Path

from conformance.cases import check_translation


def test_yarrrmltc_ex_target_encoding_mode(caplog, monkeypatch):
    check_translation(Path(__file__).parent, caplog, monkeypatch)
