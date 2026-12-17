from yatter.constants import RML
from yatter.rml.document import Document


def test_yarrrml_norm_tc_0021():
    assert Document({}).expression("$(name)") == (RML.reference, "name")
