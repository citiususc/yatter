from pathlib import Path

from conformance.cases import check_translation


def test_yarrrmltc_termt_008(caplog, monkeypatch):
    check_translation(Path(__file__).parent, caplog, monkeypatch)
