"""Normalization and comparison of RML rules and RDF output for the YARRRML test cases.

The rules are compared after `canonical()`:
  - all shortcuts of the RML specs expanded (RML Core: constant and reference shortcuts; RML-FNML: constant expression
    shortcuts; RML-IO, RML-CC and RML-LV define none), and rml:class:
    rml:subject/predicate/object/graph/datatype/language -> term map with rml:constant;
    rml:function/parameter/return/inputValue -> function/parameter/return/input value map with rml:constant;
    rml:class -> predicate-object map with rdf:type; rml:child/rml:parent -> child/parent map with rml:reference;
  - rdf:type statements that RML can infer (rml:TriplesMap, rml:SubjectMap, ...) dropped;
  - RML default term types made explicit, rml:termType on constant term maps dropped;
  - defaults dropped: rml:encoding rml:UTF-8 (RML-IO), rml:strategy rml:append and
    rml:allowEmptyListAndContainer false (RML-CC); the default term type of a gather map made explicit;
  - blank nodes that are referenced more than once copied per reference, so sharing a node
    (such as one logical source for two triples maps) or repeating it gives the same rules.
Relative IRIs (<#person>) are resolved against RULES_BASE on both sides.
"""
import re
from pathlib import Path

from rdflib import BNode, Dataset, Graph, Literal, Namespace, URIRef
from rdflib.compare import isomorphic, to_isomorphic

# A string of a Turtle document: long ones first, so that """ is not read as an empty string and a quote.
TURTLE_STRING = re.compile(r'"""(?:[^"\\]|\\.|"(?!""))*"""|\'\'\'(?:[^\'\\]|\\.|\'(?!\'\'))*\'\'\''
                           r'|"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'')
TURTLE_ESCAPE = re.compile(r"\\(.)", re.S)


def parse_turtle(g, path):
    """Parse a Turtle file into g, strictly: rdflib accepts an escape that Turtle does not have (such as \\a, which it
    reads as the control character BEL), so such an escape is an error here, as in a strict Turtle parser."""
    text = Path(path).read_text(encoding="utf-8")
    for s in TURTLE_STRING.findall(text):
        for c in TURTLE_ESCAPE.findall(s):
            if c not in "tbnrf\"'\\uU":
                raise ValueError(f"not valid Turtle: \\{c} is not a Turtle escape (in {s})")
    # The text is read with universal newlines: a clone on Windows can have CRLF line ends, which are not part of the
    # literals of the mapping.
    g.parse(data=text, format="turtle", publicID=Path(path).resolve().as_uri())


RML = Namespace("http://w3id.org/rml/")
RDF_TYPE = URIRef("http://www.w3.org/1999/02/22-rdf-syntax-ns#type")
RULES_BASE = "http://rules.test/mapping.ttl"

SHORTCUTS = {RML.subject: RML.subjectMap, RML.predicate: RML.predicateMap,
             RML.object: RML.objectMap, RML.graph: RML.graphMap,
             RML.datatype: RML.datatypeMap, RML.language: RML.languageMap,
             # RML-FNML
             RML.function: RML.functionMap, RML.parameter: RML.parameterMap,
             RML["return"]: RML.returnMap, RML.inputValue: RML.inputValueMap}
SHORTCUT_PROPERTIES = set(SHORTCUTS) | {RML["class"], RML.child, RML.parent}
INFERABLE_TYPES = {RML[t] for t in (
    "TriplesMap", "SubjectMap", "PredicateObjectMap", "PredicateMap", "ObjectMap", "RefObjectMap",
    "GraphMap", "TermMap", "DatatypeMap", "LanguageMap", "LogicalSource", "Join", "ChildMap",
    "ParentMap", "ExpressionMap", "FunctionExecution", "Input", "FunctionMap", "ParameterMap",
    "ReturnMap", "InputValueMap")}


def parse_rules(path_or_data, data=False):
    g = Graph()
    if data:
        g.parse(data=path_or_data, format="turtle", publicID=RULES_BASE)
    else:
        g.parse(path_or_data, format="turtle", publicID=RULES_BASE)
    return g


def shortcuts_in(g):
    return sorted({str(p)[len(RML):] for p in g.predicates() if p in SHORTCUT_PROPERTIES})


def expand_shortcuts(g: Graph) -> Graph:
    """The rules with every shortcut of the RML specs written as the expression map it stands for, and rml:class as a
    predicate-object map with rdf:type (the form of the expected RML of the cases)."""
    g = Graph() + g
    for s, p, o in list(g):
        if p in SHORTCUTS:
            g.remove((s, p, o))
            tm = BNode()
            g.add((s, SHORTCUTS[p], tm))
            g.add((tm, RML.constant, o))
        elif p in (RML.child, RML.parent):
            g.remove((s, p, o))
            tm = BNode()
            g.add((s, RML.childMap if p == RML.child else RML.parentMap, tm))
            g.add((tm, RML.reference, o))
    for sm, _, c in list(g.triples((None, RML["class"], None))):
        g.remove((sm, RML["class"], c))
        for tmap in list(g.subjects(RML.subjectMap, sm)):
            pom, pm, om = BNode(), BNode(), BNode()
            g.add((tmap, RML.predicateObjectMap, pom))
            g.add((pom, RML.predicateMap, pm))
            g.add((pm, RML.constant, RDF_TYPE))
            g.add((pom, RML.objectMap, om))
            g.add((om, RML.constant, c))
    return g


def canonical(g: Graph, keep_stated_defaults: bool = False) -> Graph:
    """The rules in canonical form; with keep_stated_defaults, the stated rml:encoding and rml:strategy stay,
    as YARRRML states them too (encoding: utf-8, strategy: append)."""
    g = expand_shortcuts(g)
    for s, o in list(g.subject_objects(RDF_TYPE)):
        if o in INFERABLE_TYPES:
            g.remove((s, RDF_TYPE, o))
    if not keep_stated_defaults:
        g.remove((None, RML.encoding, RML["UTF-8"]))  # the default encoding of RML-IO
        g.remove((None, RML.strategy, RML.append))  # the default strategy of RML-CC
    g.remove((None, RML.allowEmptyListAndContainer, Literal(False)))  # the default of RML-CC

    def has(n, p):
        return (n, p, None) in g
    for tm in set(g.objects(None, RML.datatypeMap)):  # a datatype map gives IRIs, a language map literals
        g.remove((tm, RML.termType, RML.IRI))
    for tm in set(g.objects(None, RML.languageMap)):
        g.remove((tm, RML.termType, RML.Literal))
    # A function, parameter or return map (RML-FNML) gives IRIs, as a predicate map does.
    for p in (RML.subjectMap, RML.predicateMap, RML.objectMap, RML.graphMap, RML.inputValueMap,
              RML.functionMap, RML.parameterMap, RML.returnMap):
        for tm in set(g.objects(None, p)):
            if has(tm, RML.constant):
                g.remove((tm, RML.termType, None))
                continue
            if has(tm, RML.gather) and not has(tm, RML.termType):
                # RML-CC: a gather map without template, constant or reference has a new blank node as head;
                # with a template (or constant) it is named, an IRI by default as for any template.
                if not any(has(tm, q) for q in (RML.template, RML.constant, RML.reference)):
                    g.add((tm, RML.termType, RML.BlankNode))
                elif has(tm, RML.template):
                    g.add((tm, RML.termType, RML.IRI))
                continue
            if has(tm, RML.termType) or has(tm, RML.parentTriplesMap) or has(tm, RML.functionExecution) \
                    or has(tm, RML.gather):
                continue  # explicit, a join, or a default this module does not infer
            # An input value map (RML-FNML) follows the rules of an object map.
            literal = p in (RML.objectMap, RML.inputValueMap) and any(
                has(tm, q) for q in (RML.reference, RML.datatypeMap, RML.languageMap))
            g.add((tm, RML.termType, RML.Literal if literal else RML.IRI))
    return _unshare(g)


def _unshare(g: Graph) -> Graph:
    """Copy every blank node per incoming reference (blank-node subgraphs become trees)."""
    out = Graph()

    def copy(node, seen):
        if not isinstance(node, BNode):
            return node
        if node in seen:  # cycle through blank nodes: keep the node itself
            return node
        new = BNode()
        for p, o in g.predicate_objects(node):
            out.add((new, p, copy(o, seen | {node})))
        return new

    roots = {s for s in g.subjects() if not isinstance(s, BNode)} | \
            {s for s in g.subjects() if isinstance(s, BNode) and (None, None, s) not in g}
    for s in roots:
        if isinstance(s, BNode):
            s2 = BNode()
            for p, o in g.predicate_objects(s):
                out.add((s2, p, copy(o, {s})))
        else:
            for p, o in g.predicate_objects(s):
                out.add((s, p, copy(o, set())))
    return out


def same_rules(a: Graph, b: Graph) -> bool:
    return isomorphic(canonical(a), canonical(b))


def diff_rules(expected: Graph, actual: Graph, limit=12):
    from rdflib.compare import graph_diff
    _, only_e, only_a = graph_diff(to_isomorphic(canonical(expected)), to_isomorphic(canonical(actual)))
    fmt = lambda t: " ".join(x.n3() if not isinstance(x, BNode) else "[]" for x in t)

    def top(ts):  # triples about named resources say most; blank-node subtrees follow from them
        named = [t for t in ts if not isinstance(t[0], BNode)]
        return sorted(named or ts)
    return ([fmt(t) for t in top(only_e)][:limit], [fmt(t) for t in top(only_a)][:limit])


Q = Namespace("urn:quad:")
XSD_STRING = URIRef("http://www.w3.org/2001/XMLSchema#string")


def quads_as_graph(path_or_data, fmt="nquads", data=False):
    """N-Quads as one graph (every quad a resource), so that isomorphism covers named graphs and blank nodes."""
    ds = Dataset()
    if data:
        ds.parse(data=path_or_data, format=fmt)
    else:
        ds.parse(path_or_data, format=fmt)
    g = Graph()
    for s, p, o, c in ds.quads((None, None, None, None)):
        if isinstance(o, Literal) and o.datatype == XSD_STRING:
            o = Literal(str(o))  # RDF 1.1: a simple literal is an xsd:string; "Alice" and "Alice"^^xsd:string are one literal
        q = BNode()
        g.add((q, Q.s, s))
        g.add((q, Q.p, p))
        g.add((q, Q.o, o))
        if c is not None and c != ds.default_context.identifier and str(c) != "urn:x-rdflib:default":
            g.add((q, Q.g, c))
    return g


def same_output(a: Graph, b: Graph) -> bool:
    return isomorphic(a, b)
