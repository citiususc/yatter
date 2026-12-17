from pathlib import Path

import yatter
from conformance.cases import check_rules, read_mapping
from conformance.rml_compare import parse_rules


def test_yarrrml_memory_tc_0004():
    folder = Path(__file__).parent
    expected = parse_rules((folder / "mapping.ttl").read_text(encoding="utf-8"), data=True)
    actual = parse_rules(yatter.translate(read_mapping(folder)), data=True)
    check_rules(expected, actual)
