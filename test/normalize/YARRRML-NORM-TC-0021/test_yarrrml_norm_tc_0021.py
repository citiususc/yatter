from yatter.constants import RML
from yatter.standard_document import Document


def test_yarrrml_norm_tc_0021():
    assert Document({}).expression("$(name)") == (RML.reference, "name")
