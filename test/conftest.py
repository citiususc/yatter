"""Known gaps when migrating Yatter's historical RML fixtures."""

import pytest


PENDING_SUITES = {
    "rml-in-memory": "In-memory source descriptions are outside the current RML profile",
    "rml-star": "Quoted triples maps are outside the current RML profile",
}

PENDING_CASES = {
    "YARRRML-FNML-TC-0005": "Historical inline function-call syntax is outside the current YARRRML draft",
    "YARRRML-FNML-TC-0009": "Historical inline join syntax is outside the current YARRRML draft",
}


def pytest_collection_modifyitems(items):
    for item in items:
        # Parameterized inverse tests share fixtures with the forward suite.
        fixture = getattr(getattr(item, "callspec", None), "params", {}).get("path", item.path)
        for part in fixture.parts:
            reason = PENDING_CASES.get(part) or PENDING_SUITES.get(part)
            if reason:
                item.add_marker(pytest.mark.skip(reason=reason))
                break
