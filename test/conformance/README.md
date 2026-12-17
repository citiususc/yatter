# YARRRML conformance tests

The original fixtures, the manifest, and the comparator come from
kg-construct/yarrrml at commit `53bbee11166c7658523fc4cdf971b9c2db94e8f2`.
The manifest's `folder` column records each original fixture path. Here each
folder is named by ID within its original section. The vendored files retain
the upstream [Creative Commons Attribution 4.0 International license](LICENSE).

- [Upstream manifest and fixtures](https://github.com/kg-construct/yarrrml/tree/53bbee11166c7658523fc4cdf971b9c2db94e8f2/test-cases)
- [Unmodified upstream comparator](https://github.com/kg-construct/yarrrml/blob/53bbee11166c7658523fc4cdf971b9c2db94e8f2/test-cases/tools/rml_compare.py)
- [Specification, grammar, algorithm, and examples](https://github.com/kg-construct/yarrrml/tree/53bbee11166c7658523fc4cdf971b9c2db94e8f2/spec)

## Running the tests

From the Yatter root with pytest and Yatter's dependencies installed:

```bash
python -m pytest --collect-only -q test/conformance --ignore=test/conformance/test_roundtrip.py --ignore=test/conformance/test_inventory.py
python -m pytest -q test/conformance/yarrrml-compliance test/conformance/spec-examples test/conformance/rml-coverage
python -m pytest -q test/conformance/test_roundtrip.py test/unit/test_core_inverse.py
python -m pytest -q test/r2rml test/unit/test_profiles.py
python -m pytest -q
```

The 727 forward cases include all 55 rejections and all 8 expected warnings.
The positive cases compare the RML emitted by the public API with the reference
graph using `parse_rules` and `same_rules`. Failure output comes from
`diff_rules`. The round-trip tests use the same comparison on the forward and
re-translated graphs. RDFLib literal normalization is disabled while parsing
these tests to preserve required lexical forms.

## Fixture differences

Every `mapping.ttl` is the original. Where the specifications and original
fixture use different graph representations, `mapping.spec.ttl` holds the
corresponding graph expectation for Yatter. The test verifies that the two
graphs differ and checks Yatter against the documented expectation. Each ID,
change and normative reference appears in
[fixture-differences.csv](fixture-differences.csv).

Most differences are explicit `rdf:type` triples for sources, targets, logical
targets, and logical views. The YARRRML examples and the RML module tests differ
in which of those classes they state. The remaining two fixtures use an
untyped constant plus a constant language map. Yatter emits a language-tagged
RDF constant. The comparator is used as shipped and its equivalence rules are
unchanged.

The unit oracle is the rule graph. The suite does not require the fixture data,
a materialization engine, the network, or a neighboring YARRRML checkout.
`burp_checks_output` is upstream materialization metadata and all cases run.

## Baseline

The starting Yatter commit was `7607894ebaf1031276d46ed37b74bc814c82ef6f`.
Before changing the translator, the historical suite passed all 303 tests.
The complete corpus was then run on that commit through its CLI's YAML loader
and public API against the original expectations.

| Section | Baseline | Updated |
| --- | ---: | ---: |
| `yarrrml-compliance` | 50/385 | 385/385 |
| `spec-examples` | 0/82 | 82/82 |
| `rml-coverage` | 0/260 | 260/260 |

The updated column includes the documented expectation changes for 16
specification examples and 59 RML coverage cases. With the unmodified
expectations, 652 graphs and diagnostics match.

[Baseline results by ID and phase](baseline-results.csv).
