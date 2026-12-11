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
CASES = sorted((ROOT / "rml-core").glob("YARRRML-CORE-TC-[0-9]*/mapping.ttl"))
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


@pytest.mark.parametrize("path", CASES, ids=lambda path: path.parent.name)
def test_core_mapping(path):
    case = path.parent
    actual = yatter.translate(yatter.load_mapping(case / "mapping.yml"))
    assert actual == path.read_text()
    actual_graph = Graph().parse(data=actual, format="turtle")
    maps = list(actual_graph.subjects(RDF.type, RML.TriplesMap))
    assert maps
    for triples_map in maps:
        source = actual_graph.value(triples_map, RML.logicalSource)
        assert isinstance(actual_graph.value(source, RML.source), (BNode, URIRef))
        assert actual_graph.value(triples_map, RML.subjectMap) is not None

    number = int(case.name[-4:])
    if number <= 11:
        original = ROOT / "rml-old" / f"YARRRML-CORE_OLD-TC-{number:04d}" / "mapping.ttl"
    elif number >= 13:
        original = ROOT / "r2rml" / f"YARRRML-R2RML-TC-{number - 12:04d}" / "mapping.ttl"
    else:
        return
    original_graph = Graph().parse(original, format="turtle")
    r2rml = number >= 13
    original_maps = list(original_graph.subjects(RDF.type, RR.TriplesMap if r2rml else RML.TriplesMap))
    assert len(maps) == len(original_maps)
    assert isomorphic(
        mapping_components(actual_graph, maps),
        mapping_components(original_graph, original_maps, r2rml=r2rml),
    )
