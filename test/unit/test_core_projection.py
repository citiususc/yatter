import re
from pathlib import Path

import pytest
from rdflib import BNode, Graph, Namespace, RDF, URIRef
from rdflib.compare import isomorphic

import yatter
from yatter.constants import RML


ROOT = Path(__file__).parents[1]
RR = Namespace("http://www.w3.org/ns/r2rml#")
R2RML_EXTENSION = Namespace("http://semweb.mmlab.be/ns/rml#")
TERM_MAP_TYPES = {
    RML.TriplesMap, RML.SubjectMap, RML.PredicateMap, RML.ObjectMap,
    RML.PredicateObjectMap, RML.GraphMap, RML.JoinCondition, RML.RefObjectMap,
    RML.LanguageMap, RML.DatatypeMap,
}


def mapping_components(graph, triples_maps, r2rml=False):
    """Project the term maps and joins shared by R2RML and RML."""
    result = Graph()
    triples_maps = list(triples_maps)
    pending = triples_maps.copy()
    visited = set()
    names = {}
    for node in triples_maps:
        name = str(node).rsplit("#", 1)[-1].rsplit("/", 1)[-1]
        if r2rml:
            name = re.sub(r"_\d+$", "", name)
        names[node] = URIRef(f"http://example.test/mappings#{name}")

    while pending:
        node = pending.pop()
        if node in visited:
            continue
        visited.add(node)
        for predicate, value in graph.predicate_objects(node):
            if predicate in (RR.logicalTable, RML.logicalSource):
                continue
            if isinstance(value, BNode):
                pending.append(value)
            if r2rml:
                if str(predicate).startswith(str(RR)):
                    local = str(predicate).removeprefix(str(RR))
                    predicate = RML.reference if local == "column" else RML[local]
                elif str(predicate).startswith(str(R2RML_EXTENSION)):
                    predicate = RML[str(predicate).removeprefix(str(R2RML_EXTENSION))]
                if predicate in (RDF.type, RML.termType) and str(value).startswith(str(RR)):
                    value = RML[str(value).removeprefix(str(RR))]
            if predicate == RDF.type and value in TERM_MAP_TYPES:
                continue
            if predicate == RML.termType:
                # These term types follow from the expression or its datatype.
                if value == RML.Literal and graph.value(node, RML.datatypeMap) is not None:
                    continue
                if value == RML.IRI and graph.value(node, RML.template) is not None:
                    continue
            owner = names.get(node, node)
            if predicate in (RML.datatype, RML.language, RML.child, RML.parent):
                term = BNode()
                result.add((owner, RML[str(predicate).removeprefix(str(RML)) + "Map"], term))
                kind = RML.reference if predicate in (RML.child, RML.parent) else RML.constant
                result.add((term, kind, value))
            else:
                result.add((owner, predicate, names.get(value, value)))
    return result


@pytest.mark.parametrize("number", range(1, 17), ids=lambda n: f"YARRRML-CORE-TC-{n + 12:04d}")
def test_core_mapping(number):
    case = ROOT / "rml-core" / f"YARRRML-CORE-TC-{number + 12:04d}"
    actual = yatter.translate(yatter.load_mapping(case / "mapping.yml"))
    actual_graph = Graph().parse(data=actual, format="turtle")
    maps = list(actual_graph.subjects(RDF.type, RML.TriplesMap))
    assert maps
    for triples_map in maps:
        source = actual_graph.value(triples_map, RML.logicalSource)
        assert isinstance(actual_graph.value(source, RML.source), (BNode, URIRef))
        assert actual_graph.value(triples_map, RML.subjectMap) is not None

    original = ROOT / "r2rml" / f"YARRRML-R2RML-TC-{number:04d}" / "mapping.ttl"
    original_graph = Graph().parse(original, format="turtle")
    original_maps = list(original_graph.subjects(RDF.type, RR.TriplesMap))
    assert len(maps) == len(original_maps)
    assert isomorphic(
        mapping_components(actual_graph, maps),
        mapping_components(original_graph, original_maps, r2rml=True),
    )
