from pathlib import Path

from conformance.cases import check_translation


def test_yarrrmltc_fn_006(caplog, monkeypatch):
    check_translation(Path(__file__).parent, caplog, monkeypatch)
