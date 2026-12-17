from pathlib import Path

from conformance.cases import check_translation


def test_yarrrmltc_rml_rmltc_cc_0003_el_named(caplog, monkeypatch):
    check_translation(Path(__file__).parent, caplog, monkeypatch)
