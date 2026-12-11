"""Translate the current YARRRML specification into readable RML Turtle."""

from dataclasses import dataclass
from io import BytesIO
from itertools import groupby, product
from typing import Optional
import re

from rdflib import BNode, Literal, Namespace, RDF, RDFS, URIRef
from rdflib.term import Identifier

from . import constants as c
from .errors import InvalidMappingError
from .standard_document import ABSOLUTE_IRI, Document, MappingSerializer, RML, iri, keys, mapping, sequence
from .standard_io import Sources, Targets
from .standard_terms import Terms, modified_object, object_specs, pairs, term_spec
from .standard_views import Views

FOAF = Namespace(c.FOAF_NAMESPACE)
DCTERMS = Namespace(c.DCTERMS_NAMESPACE)
VOID = Namespace(c.VOID_NAMESPACE)
AUTHOR = re.compile(r"\s*([^<(]+?)(?:\s*<([^>]+)>)?(?:\s*\(([^)]+)\))?\s*")
COMBINATION_KEYS = (c.YARRRML_PREDICATES, c.YARRRML_OBJECTS, c.YARRRML_INVERSE_PREDICATES,
                    c.YARRRML_CONDITIONS, c.YARRRML_GRAPHS)


@dataclass
class Rule:
    node: URIRef
    source: Optional[Identifier]
    subject: dict
    base: Optional[URIRef]
    source_index: int = 0


def combination(value):
    if isinstance(value, list):
        if len(value) not in (2, 3):
            raise InvalidMappingError("A predicate-object shortcut requires two or three values")
        predicates, objects = value[:2]
        if len(value) == 3:
            objects = [modified_object(item, value[2]) for item in sequence(objects)]
        return {c.YARRRML_PREDICATES: predicates, c.YARRRML_OBJECTS: objects}
    return keys(mapping(value, "Predicate-object combination"), *COMBINATION_KEYS)


class Translation:
    def __init__(self, data):
        self.document = Document(data)
        self.add = self.document.add
        self.node = self.document.node
        self.targets = Targets(self.document)
        self.sources = Sources(self.document)
        self.terms = Terms(self.document, self.targets, self.parent_rules)
        self.sources.views = Views(self.document, self.sources, self.terms)
        self.rules = {}
        self.combinations = {}
        self.graphs = {}
        self.conditions = {}
        self.triples_maps = []

    def translate(self):
        for name in self.sources.definitions:
            self.sources.resolve(name)
        mappings = self.document.data.get(c.YARRRML_MAPPINGS)
        if not mappings:
            c.logger.warning("The YARRRML document has no mappings")
        for name, definition in mapping({} if mappings is None else mappings, c.YARRRML_MAPPINGS).items():
            self.plan_mapping(name, definition)
        for name, rules in self.rules.items():
            for rule in rules:
                self.triples_map(rule, self.graphs[name], self.conditions[name])
                for po in self.combinations[name]:
                    self.forward(rule, po)
                if rule.source is None and self.uses_references(rule.node):
                    c.logger.warning("Mapping %s uses references without a source", name)
            self.inverse(name, rules)
        self.sources.views.annotations()
        self.authors()
        output = BytesIO()
        MappingSerializer(self.document.graph).serialize(output)
        return output.getvalue().decode("utf-8").rstrip() + "\n"

    def plan_mapping(self, name, definition):
        spec = keys(mapping(definition if definition is not None else {}, "Mapping"),
                    c.YARRRML_SOURCES, c.YARRRML_SUBJECTS, c.YARRRML_PREDICATEOBJECT,
                    c.YARRRML_GRAPHS, c.YARRRML_CONDITIONS)
        sources = self.sources.references(spec.get(c.YARRRML_SOURCES))
        subjects = [term_spec(subject) for subject in sequence(spec.get(c.YARRRML_SUBJECTS))]
        variants = list(product(enumerate(sources or [None]), subjects or [term_spec(None)]))
        base = self.document.base(spec, c.YARRRML_BASE) or self.document.mapping_base
        self.rules[name] = [
            Rule(self.document.rule(name if len(variants) == 1 else f"{name}_{index}"),
                 source, subject, base, source_index)
            for index, ((source_index, source), subject) in enumerate(variants)
        ]
        self.combinations[name] = [
            combination(value) for value in sequence(spec.get(c.YARRRML_PREDICATEOBJECT, []))
        ]
        graphs = sequence(spec[c.YARRRML_GRAPHS]) if c.YARRRML_GRAPHS in spec else []
        self.graphs[name] = graphs
        self.conditions[name] = spec.get(c.YARRRML_CONDITIONS)

    def triples_map(self, rule, graphs, conditions=None):
        self.triples_maps.append(rule.node)
        self.add(rule.node, RDF.type, RML.TriplesMap)
        if rule.source is not None:
            self.add(rule.node, RML.logicalSource, rule.source)
        if rule.base is not None:
            self.add(rule.node, RML.baseIRI, rule.base)
        subject = self.node(rule.node, RML.subjectMap)
        self.terms.term(subject, rule.subject, "subject")
        self.terms.conditions(subject, conditions)
        self.graph_maps(subject, graphs)
        return subject

    def uses_references(self, node):
        for prop, value in self.document.graph.predicate_objects(node):
            if prop in {RML.reference, RML.template}:
                return True
            if prop not in {RML.parentMap, RML.logicalTarget} and isinstance(value, BNode):
                if self.uses_references(value):
                    return True
        return False

    def graph_maps(self, owner, graphs):
        for graph in graphs:
            spec = term_spec(graph)
            if spec.get(c.YARRRML_VALUE) == "defaultGraph":
                spec[c.YARRRML_VALUE] = str(RML.defaultGraph)
            self.terms.term(self.node(owner, RML.graphMap), spec, "graph")

    def predicate_maps(self, node, predicates, conditions=None):
        for predicate in predicates:
            spec = term_spec(predicate)
            if spec.get(c.YARRRML_VALUE) == "a":
                spec[c.YARRRML_VALUE] = str(RDF.type)
            predicate_map = self.node(node, RML.predicateMap)
            self.terms.term(predicate_map, spec, "predicate")
            self.terms.conditions(predicate_map, conditions)

    def is_rdf_type(self, value):
        text = term_spec(value).get(c.YARRRML_VALUE)
        return isinstance(text, str) and (text == "a" or self.document.expand(text) == str(RDF.type))

    def forward(self, rule, po):
        predicates = sequence(po.get(c.YARRRML_PREDICATES, []))
        inverse = po.get(c.YARRRML_INVERSE_PREDICATES)
        if not predicates:
            if inverse is not None:
                return
            raise InvalidMappingError("A predicate-object combination requires a predicate")
        if c.YARRRML_OBJECTS not in po:
            raise InvalidMappingError("A predicate-object combination requires an object")
        objects = object_specs(po[c.YARRRML_OBJECTS])
        conditions = po.get(c.YARRRML_CONDITIONS)
        # rdf:type changes the default object type. Give it its own group only
        # when both defaults occur in the same combination.
        groups = {}
        for predicate in predicates:
            default_type = "iri" if self.is_rdf_type(predicate) else "literal"
            groups.setdefault(default_type, []).append(predicate)
        for default_type, group in groups.items():
            pom = self.node(rule.node, RML.predicateObjectMap)
            self.predicate_maps(pom, group, conditions)
            for spec in objects:
                if c.YARRRML_MAPPING in spec:
                    parents = self.parent_rules(spec[c.YARRRML_MAPPING])
                    self.references(pom, parents, pairs(spec.get(c.YARRRML_CONDITIONS), "A join condition"))
                else:
                    self.terms.term(self.node(pom, RML.objectMap), spec, "object", default_type)
            if c.YARRRML_GRAPHS in po:
                self.graph_maps(pom, sequence(po[c.YARRRML_GRAPHS]))

    def parent_rules(self, mapping_names):
        result = []
        for name in sequence(mapping_names):
            if not isinstance(name, (str, int)) or name not in self.rules:
                raise InvalidMappingError(f"Undefined mapping: {name!r}")
            result.extend(self.rules[name])
        return result

    def references(self, pom, rules, conditions):
        for rule in rules:
            reference = self.node(pom, RML.objectMap)
            self.add(reference, RML.parentTriplesMap, rule.node)
            self.terms.joins(reference, conditions)

    def inverse(self, name, forward_rules):
        object_number = 0
        source_rules = [list(rules) for _, rules in groupby(forward_rules, key=lambda rule: rule.source_index)]
        for po in self.combinations[name]:
            if c.YARRRML_INVERSE_PREDICATES not in po:
                continue
            if c.YARRRML_OBJECTS not in po:
                raise InvalidMappingError("An inverse predicate requires an object")
            predicates = sequence(po[c.YARRRML_INVERSE_PREDICATES])
            conditions = po.get(c.YARRRML_CONDITIONS)
            graphs = self.graphs[name] + (sequence(po[c.YARRRML_GRAPHS]) if c.YARRRML_GRAPHS in po else [])
            for obj in object_specs(po[c.YARRRML_OBJECTS]):
                if any(not has_subject_value(rule.subject) for rule in forward_rules):
                    raise InvalidMappingError("An inverse predicate requires a subject with a value")
                referenced = c.YARRRML_MAPPING in obj
                if referenced:
                    if conditions or self.conditions[name]:
                        raise InvalidMappingError("A condition on an inverse predicate cannot apply to a join")
                    combinations = [
                        (rule.source, rule.subject, rule.base, forward_rules)
                        for rule in self.parent_rules(obj[c.YARRRML_MAPPING])
                    ]
                    joins = [(parent, child) for child, parent in pairs(
                        obj.get(c.YARRRML_CONDITIONS), "A join condition"
                    )]
                else:
                    if obj.get(c.YARRRML_TYPE, "literal") == "literal":
                        if not sequence(po.get(c.YARRRML_PREDICATES, [])) or not all(
                            self.is_rdf_type(pred) for pred in sequence(po[c.YARRRML_PREDICATES])
                        ) or c.YARRRML_TYPE in obj:
                            raise InvalidMappingError("An inverse predicate cannot have a literal object")
                    combinations = [
                        (rules[0].source, obj, rules[0].base, rules) for rules in source_rules
                    ]
                    joins = []
                for index, (source, subject, base, rules) in enumerate(combinations):
                    inverse_name = f"{name}_inverse_{object_number}"
                    if len(combinations) > 1:
                        inverse_name += f"_{index}"
                    rule = Rule(self.document.rule(inverse_name), source, subject, base)
                    self.triples_map(rule, graphs, None if referenced else self.conditions[name])
                    pom = self.node(rule.node, RML.predicateObjectMap)
                    self.predicate_maps(pom, predicates, conditions)
                    if referenced:
                        self.references(pom, rules, joins)
                    else:
                        for forward_rule in rules:
                            self.terms.term(self.node(pom, RML.objectMap), forward_rule.subject, "object", "iri")
                object_number += 1

    def authors(self):
        authors = self.document.data.get(c.YARRRML_AUTHORS)
        if authors is None:
            return
        dataset = self.document.rule("rules")
        self.add(dataset, RDF.type, VOID.Dataset)
        for rule in self.triples_maps:
            self.add(dataset, VOID.exampleResource, rule)
        for author in sequence(authors):
            if isinstance(author, str) and ABSOLUTE_IRI.match(author) and " " not in author:
                self.add(dataset, DCTERMS.contributor, iri(author, "author WebID"))
                continue
            if isinstance(author, str):
                match = AUTHOR.fullmatch(author)
                if match is None:
                    raise InvalidMappingError(f"Invalid author: {author!r}")
                author = dict(zip(("name", "email", "website"), match.groups()))
            spec = mapping(author, "Author")
            person = self.node(dataset, DCTERMS.contributor, FOAF.Person)
            if spec.get("name"):
                self.add(person, RDFS.label, Literal(spec["name"]))
            if spec.get("email"):
                self.add(person, FOAF.mbox, iri("mailto:" + spec["email"], "author email"))
            if spec.get("website"):
                self.add(person, FOAF.homepage, iri(spec["website"], "author website"))


def has_subject_value(subject):
    return any(key in subject and subject[key] is not None for key in (
        c.YARRRML_VALUE, c.YARRRML_FUNCTION, c.YARRRML_GATHER, *c.YARRRML_GATHER_AS_OPTIONS
    ))


def translate_standard(data):
    return Translation(data).translate()
