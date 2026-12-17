from pathlib import Path

from conformance.cases import check_translation


def test_yarrrmltc_ex_override_prefix(caplog, monkeypatch):
    check_translation(Path(__file__).parent, caplog, monkeypatch)
