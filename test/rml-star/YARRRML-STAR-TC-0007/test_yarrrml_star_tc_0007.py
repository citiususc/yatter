import logging
from pathlib import Path

import yatter
from conformance.cases import read_mapping


def test_yarrrml_star_tc_0007_rejects_quoted_triples(caplog):
    with caplog.at_level(logging.ERROR, logger=yatter.logger.name):
        assert yatter.translate(read_mapping(Path(__file__).parent)) is None
    assert "RML-Star" in caplog.text or "Invalid IRI" in caplog.text
