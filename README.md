# YATTER
<p align="center">
  <img title="logo" alt="YATTER" src="https://raw.githubusercontent.com/citiususc/yatter/main/logo/logo.png"  width="300" height="300"/>
</p>


![GitHub](https://img.shields.io/github/license/citiususc/yatter?style=flat)
[![Test](https://github.com/citiususc/yatter/actions/workflows/testgha.yml/badge.svg)](https://github.com/citiususc/yatter/actions/workflows/testgha.yml)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.7024500.svg)](https://doi.org/10.5281/zenodo.7024500)
[![PyPI](https://img.shields.io/pypi/v/yatter?style=flat)](https://pypi.org/project/yatter)
![GitHub Release Date](https://img.shields.io/github/release-date/citiususc/yatter)
[![codecov](https://codecov.io/gh/citiususc/yatter/branch/main/graph/badge.svg?token=QUWCG214SG)](https://codecov.io/gh/citiususc/yatter)

The tool translates mapping rules from YARRRML in a turtle-based serialization of RML or R2RML.

## Installation:
```
pip install yatter
```

## Execution from CLI
To execute from command line run the following:

- From YARRRML to \[R2\]RML
```bash
python3 -m yatter -i path_to_input_yarrrml.yml -o path_to_rdf_mapping.ttl [-f R2RML]
```

- From \[R2\]RML to YARRRML 
```bash
python3 -m yatter -i path_to_input_rdf_mapping.ttl -o path_to_output_yarrrml.yml [-f R2RML]
```

The CLI defaults to `RML` (`http://w3id.org/rml/`) in both directions. Use
`-f R2RML` for relational mappings in the R2RML vocabulary. Yatter writes
Turtle with prefixes and indented mapping blocks in source order.

## Execution as a library

If you want to include the module in your implementation:
- for translating **YARRRML mapping** to **RML mappings** (and inverse):
```python
import yatter
from rdflib import Graph
# YARRRML to RML. The loader retains number spellings such as 1.50.
with open("path-to-yarrrml.yml", encoding="utf-8") as mapping_file:
    yarrrml_mapping = yatter.load_mapping(mapping_file)
rml_content = yatter.translate(yarrrml_mapping)
# RML to YARRRML
rml_graph = Graph().parse("path-to-rml-mapping.ttl", format="turtle")
yarrrml_content = yatter.inverse_translate(rml_graph)
```
- for translating **YARRRML mappings** to **R2RML mappings** (and inverse):
```python
import yatter
from ruamel.yaml import YAML
from yatter.constants import R2RML_NAMESPACE

# YARRRML to R2RML
yaml = YAML(typ='safe', pure=True)
with open("path-to-yarrrml.yml") as mapping_file:
    yarrrml_mapping = yaml.load(mapping_file)
rml_content = yatter.translate(yarrrml_mapping, mapping_format=R2RML_NAMESPACE)
# R2RML to YARRRML
r2rml_graph = Graph().parse("path-to-r2rml-mapping.ttl", format="turtle")
yarrrml_content = yatter.inverse_translate(r2rml_graph, mapping_format=R2RML_NAMESPACE)
```
- for merging TriplesMap based on id:
```python
import yatter
from ruamel.yaml import YAML

yaml = YAML(typ='safe', pure=True)
list_yarrrml_mappings = []
for mapping_path in ["mapping1.yml", "mapping2.yml"]:
    with open(mapping_path) as mapping_file:
        list_yarrrml_mappings.append(yaml.load(mapping_file))
yarrrml_content = yatter.merge_mappings(list_yarrrml_mappings)
```

## Migrating from the previous RML profile

Remove `-f RML-OLD` from CLI invocations and omit `mapping_format` in Python
calls, or pass `yatter.constants.RML_NAMESPACE` explicitly. The CLI rejects
`RML-OLD` and the API rejects the previous namespace
`http://semweb.mmlab.be/ns/rml#`. Re-export existing YARRRML to generate current
RML mapping files. For legacy Turtle without its original YARRRML, migrate the
mapping constructs before importing, since file sources, SQL sources, joins,
function executions, and targets have structural changes across the vocabularies.

For SQL sources, use a JDBC access string and put the query or table name in
`iterator`. Select `sql2008query` or `sql2008table` as appropriate. For functions,
use `function` and `parameters`. For joins, use `mapping` and a
`[child expression, parent expression]` condition. Quoted and non-asserted
triples maps from RML-Star are retired.

## Specification and tests

The reference is the [YARRRML specification (2026-12-16)](https://w3id.org/rml/yarrrml/spec/20261216/).
The mappings use [RML Core](https://w3id.org/rml/core/spec),
[RML-IO](https://w3id.org/rml/io/spec), [RML-FNML](https://w3id.org/rml/fnml/spec),
[RML-CC](https://w3id.org/rml/cc/spec), and [RML Logical Views](https://w3id.org/rml/lv/spec).
The inverse translator emits the expanded rule structure when the original
YARRRML shorthand cannot be recovered from RDF.

From the Yatter root, after installing the test dependencies:

```bash
poetry install --with test
poetry run pytest --collect-only -q test/conformance
poetry run pytest -q
```

The [conformance suite](test/conformance/README.md) records the pinned reference,
fixture differences, and commands for translation and inverse checks.

## Cite this work:
If you used Yatter in your work, please cite the [ICWE2023](https://icwe2023.webengineering.org/program/) [paper](http://davidchavesfraga.com/outcomes/papers/2023/iglesias2023yatter.pdf):

```bib
@inproceedings{iglesias2023human,
  title={Human-Friendly RDF Graph Construction: Which One Do You Chose?},
  author={Iglesias-Molina, Ana and Chaves-Fraga, David and Dasoulas, Ioannis and Dimou, Anastasia},
  booktitle={International Conference on Web Engineering},
  pages={262--277},
  year={2023},
  doi={10.1007/978-3-031-34444-2_19},
  organization={Springer}
}
```

## Authors
CiTIUS - Universidade de Santiago de Compostela (2023-now):
- [David Chaves-Fraga](mailto:david.chaves@usc.es)
- Rubén Buján Vide (Final bachelor thesis - Mapping normalization, RML-cc and library management)

Ontology Engineering Group - Universidad Politécnica de Madrid (2021-2023):
- David Chaves-Fraga
- Marino González García (Final bachelor thesis - Systematic Testing)
- Luis López Piñero (Final bachelor thesis - v0.1)



