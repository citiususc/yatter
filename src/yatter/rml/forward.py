"""Translate the current YARRRML specification into readable RML Turtle."""

import re
from dataclasses import dataclass
from itertools import groupby, product
from typing import Optional, Union

from rdflib import Literal, Namespace, RDF, RDFS, URIRef

from .. import constants as c
from ..errors import InvalidMappingError
from .http_request import HttpRequests
from .incremental import expand_incremental
from .document import ABSOLUTE_IRI, Document, RML, iri, keys, mapping, sequence
from .logical_sources import LogicalSources
from .logical_targets import LogicalTargets
from .term_maps import Terms, condition_specs, modified_object, object_specs, pairs, term_spec
from .logical_views import Views
from ..turtle import TurtleBlock

FOAF = Namespace(c.FOAF_NAMESPACE)
DCTERMS = Namespace(c.DCTERMS_NAMESPACE)
VOID = Namespace(c.VOID_NAMESPACE)
AUTHOR = re.compile(r"\s*([^<(]+?)(?:\s*<([^>]+)>)?(?:\s*\(([^)]+)\))?\s*")
COMBINATION_KEYS = (c.YARRRML_PREDICATES, c.YARRRML_OBJECTS, c.YARRRML_INVERSE_PREDICATES,
                    c.YARRRML_CONDITIONS, c.YARRRML_GRAPHS)


@dataclass
class TriplesMap:
    node: URIRef
    source: Optional[Union[URIRef, TurtleBlock]]
    subject: dict
    base: Optional[URIRef]
    source_index: int = 0
    conditions: Optional[Union[dict, list]] = None


@dataclass
class MappingPlan:
    rules: list[TriplesMap]
    graphs: list
    combinations: list[dict]
    conditions: Optional[Union[dict, list]]


def combination(value):
    if isinstance(value, list):
        if len(value) not in (2, 3):
            raise InvalidMappingError("A predicate-object shortcut requires two or three values")
        predicates, objects = value[:2]
        if len(value) == 3:
            objects = [modified_object(item, value[2]) for item in sequence(objects)]
        return {c.YARRRML_PREDICATES: predicates, c.YARRRML_OBJECTS: objects}
    return keys(mapping(value, "Predicate-object combination"), *COMBINATION_KEYS,
                allowed=())


class RmlTranslation:
    def __init__(self, data):
        self.document = Document(data)
        self.turtle = self.document.turtle
        http = HttpRequests(self.document)
        self.targets = LogicalTargets(self.document, http)
        self.sources = LogicalSources(self.document, http)
        self.terms = Terms(self.document, self.targets, self.parent_rules)
        self.sources.views = Views(self.document, self.sources, self.terms)
        self.mappings = {}
        self.incremental_rules = {}
        self.triples_maps = []

    def translate(self):
        for name in self.sources.definitions:
            self.sources.resolve(name)
        self.targets.dynamic.generate(self.sources)
        mappings = self.document.data.get(c.YARRRML_MAPPINGS)
        if not mappings:
            c.logger.warning("The YARRRML document has no mappings")
        for name, definition in mapping({} if mappings is None else mappings, c.YARRRML_MAPPINGS).items():
            self.plan_mapping(name, definition)
        self.sources.views.validate_annotation_targets()
        for name, plan in self.mappings.items():
            for rule in plan.rules:
                block = self.triples_map(rule, plan.graphs, plan.conditions)
                for po in plan.combinations:
                    self.write_predicate_objects(block, po)
                if rule.source is None and block.uses_references:
                    c.logger.warning("Mapping %s uses references without a source", name)
                self.turtle.statement(rule.node, block)
            self.write_inverse_predicates(name, plan)
        self.authors()
        return self.turtle.render()

    def plan_mapping(self, name, definition):
        if not definition:
            raise InvalidMappingError(f"Mapping {name!r} has no content")
        spec = keys(mapping(definition, "Mapping"),
                    c.YARRRML_SOURCES, c.YARRRML_SUBJECTS, c.YARRRML_PREDICATEOBJECT,
                    c.YARRRML_GRAPHS, c.YARRRML_CONDITIONS, allowed=(c.YARRRML_BASE, "changeDetection"))
        if "changeDetection" in spec:
            variants = []
            for operation, variant in expand_incremental(self.document, spec, self.sources, combination):
                variant_name = f"{name}-{operation}"
                self.plan_mapping(variant_name, variant)
                variants.append(variant_name)
            self.incremental_rules[name] = variants
            return
        sources = self.sources.references(spec.get(c.YARRRML_SOURCES))
        subjects = [term_spec(subject) for subject in sequence(spec.get(c.YARRRML_SUBJECTS))]
        variants = list(product(enumerate(sources or [None]), subjects or [term_spec(None)]))
        base = self.document.base(spec, c.YARRRML_BASE) or self.document.mapping_base
        conditions = spec.get(c.YARRRML_CONDITIONS)
        rules = [
            TriplesMap(
                node=self.document.rule(name if len(variants) == 1 else f"{name}_{index}"),
                source=source,
                subject=subject,
                base=base,
                source_index=source_index,
                conditions=conditions,
            )
            for index, ((source_index, source), subject) in enumerate(variants)
        ]
        combinations = [
            combination(value)
            for value in sequence(spec.get(c.YARRRML_PREDICATEOBJECT, []))
        ]
        graphs = sequence(spec[c.YARRRML_GRAPHS]) if c.YARRRML_GRAPHS in spec else []
        self.mappings[name] = MappingPlan(rules, graphs, combinations, conditions)

    def triples_map(self, rule, graphs, conditions=None):
        self.triples_maps.append(rule.node)
        self.targets.dynamic.source = rule.source
        block = self.turtle.block()
        block.types(RML.TriplesMap)
        if rule.source is not None:
            block.property(RML.logicalSource, rule.source)
        if rule.base is not None:
            block.property(RML.baseIRI, rule.base)
        with block.nested(RML.subjectMap) as subject:
            self.terms.term(subject, rule.subject, "subject")
            self.terms.conditions(subject, conditions)
            self.graph_maps(subject, graphs)
        return block

    def graph_maps(self, owner, graphs):
        for graph in graphs:
            spec = term_spec(graph)
            if spec.get(c.YARRRML_VALUE) == "defaultGraph":
                spec[c.YARRRML_VALUE] = str(RML.defaultGraph)
            with owner.nested(RML.graphMap) as graph_map:
                self.terms.term(graph_map, spec, "graph")

    def predicate_maps(self, node, predicates, conditions=None):
        for predicate in predicates:
            spec = term_spec(predicate)
            if spec.get(c.YARRRML_VALUE) == "a":
                spec[c.YARRRML_VALUE] = str(RDF.type)
            with node.nested(RML.predicateMap) as predicate_map:
                self.terms.term(predicate_map, spec, "predicate")
                self.terms.conditions(predicate_map, conditions)

    def is_rdf_type(self, value):
        text = term_spec(value).get(c.YARRRML_VALUE)
        return isinstance(text, str) and (text == "a" or self.document.expand(text) == str(RDF.type))

    def write_predicate_objects(self, block, po):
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
            with block.nested(RML.predicateObjectMap) as pom:
                self.predicate_maps(pom, group, conditions)
                for spec in objects:
                    if c.YARRRML_MAPPING in spec:
                        parents = self.parent_rules(spec[c.YARRRML_MAPPING])
                        self.references(pom, parents, pairs(spec.get(c.YARRRML_CONDITIONS), "A join condition"))
                    else:
                        with pom.nested(RML.objectMap) as object_map:
                            self.terms.term(object_map, spec, "object", default_type)
                if c.YARRRML_GRAPHS in po:
                    self.graph_maps(pom, sequence(po[c.YARRRML_GRAPHS]))

    def parent_rules(self, mapping_names):
        result = []
        for name in sequence(mapping_names):
            if not isinstance(name, (str, int)):
                raise InvalidMappingError(f"Undefined mapping: {name!r}")
            if name in self.incremental_rules:
                for variant in self.incremental_rules[name]:
                    result.extend(self.mappings[variant].rules)
            elif name in self.mappings:
                result.extend(self.mappings[name].rules)
            else:
                raise InvalidMappingError(f"Undefined mapping: {name!r}")
        return result

    def references(self, pom, rules, conditions):
        for rule in rules:
            with pom.nested(RML.objectMap) as reference:
                reference.property(RML.parentTriplesMap, rule.node)
                self.terms.joins(reference, conditions)

    def write_inverse_predicates(self, name, plan):
        forward_rules = plan.rules
        object_number = 0
        source_rules = [list(rules) for _, rules in groupby(forward_rules, key=lambda rule: rule.source_index)]
        for po in plan.combinations:
            if c.YARRRML_INVERSE_PREDICATES not in po:
                continue
            if c.YARRRML_OBJECTS not in po:
                raise InvalidMappingError("An inverse predicate requires an object")
            predicates = sequence(po[c.YARRRML_INVERSE_PREDICATES])
            conditions = po.get(c.YARRRML_CONDITIONS)
            graphs = plan.graphs
            po_graphs = sequence(po[c.YARRRML_GRAPHS]) if c.YARRRML_GRAPHS in po else []
            if any(not has_term_value(term_spec(graph)) for graph in graphs + po_graphs):
                raise InvalidMappingError("An inverse predicate requires graphs with a value")
            for obj in object_specs(po[c.YARRRML_OBJECTS]):
                if any(not has_term_value(rule.subject) for rule in forward_rules):
                    raise InvalidMappingError("An inverse predicate requires a subject with a value")
                referenced = c.YARRRML_MAPPING in obj
                if referenced:
                    if conditions or plan.conditions:
                        raise InvalidMappingError("A condition on an inverse predicate cannot apply to a join")
                    for term in predicates + graphs + po_graphs:
                        spec = term_spec(term)
                        value = spec.get(c.YARRRML_VALUE)
                        if (not isinstance(value, str) or c.YARRRML_FUNCTION in spec
                                or self.document.expression(value)[0] != RML.constant):
                            raise InvalidMappingError("Inverse predicates and graphs on a join must be constant")
                    parents = self.parent_rules(obj[c.YARRRML_MAPPING])
                    if any(not has_term_value(rule.subject) for rule in parents):
                        raise InvalidMappingError("An inverse predicate requires a parent subject with a value")
                    combinations = [
                        (rule.source, rule.subject, rule.base, forward_rules, rule.conditions)
                        for rule in parents
                    ]
                    joins = [(parent, child) for child, parent in pairs(
                        obj.get(c.YARRRML_CONDITIONS), "A join condition"
                    )]
                else:
                    if not has_term_value(obj):
                        raise InvalidMappingError("An inverse predicate requires an object with a value")
                    if any(obj.get(key) is not None for key in (c.YARRRML_DATATYPE, c.YARRRML_LANGUAGE)):
                        raise InvalidMappingError("An inverse predicate cannot have a literal object")
                    if obj.get(c.YARRRML_TYPE, "literal") == "literal":
                        if not sequence(po.get(c.YARRRML_PREDICATES, [])) or not all(
                            self.is_rdf_type(pred) for pred in sequence(po[c.YARRRML_PREDICATES])
                        ) or c.YARRRML_TYPE in obj:
                            raise InvalidMappingError("An inverse predicate cannot have a literal object")
                    obj = dict(obj)
                    subject_conditions = (
                        condition_specs(plan.conditions) + condition_specs(conditions)
                        + condition_specs(obj.pop(c.YARRRML_CONDITIONS, None))
                    )
                    combinations = [
                        (rules[0].source, obj, rules[0].base, rules, subject_conditions)
                        for rules in source_rules
                    ]
                    joins = []
                for index, (source, subject, base, rules, subject_conditions) in enumerate(combinations):
                    inverse_name = f"{name}_inverse_{object_number}"
                    if len(combinations) > 1:
                        inverse_name += f"_{index}"
                    rule = TriplesMap(self.document.rule(inverse_name), source, subject, base)
                    block = self.triples_map(rule, graphs, subject_conditions)
                    with block.nested(RML.predicateObjectMap) as pom:
                        self.predicate_maps(pom, predicates)
                        if referenced:
                            self.references(pom, rules, joins)
                        else:
                            for forward_rule in rules:
                                with pom.nested(RML.objectMap) as object_map:
                                    self.terms.term(object_map, forward_rule.subject, "object", "iri")
                        self.graph_maps(pom, po_graphs)
                    self.turtle.statement(rule.node, block)
                object_number += 1

    def authors(self):
        authors = self.document.data.get(c.YARRRML_AUTHORS)
        if authors is None:
            return
        dataset_iri = self.document.rule("rules")
        dataset = self.turtle.block()
        dataset.types(VOID.Dataset)
        for rule in self.triples_maps:
            dataset.property(VOID.exampleResource, rule)
        for author in sequence(authors):
            if isinstance(author, str) and ABSOLUTE_IRI.match(author) and " " not in author:
                dataset.property(DCTERMS.contributor, iri(author, "author WebID"))
                continue
            if isinstance(author, str):
                match = AUTHOR.fullmatch(author)
                if match is None:
                    raise InvalidMappingError(f"Invalid author: {author!r}")
                author = dict(zip(("name", "email", "website"), match.groups()))
            spec = mapping(author, "Author")
            with dataset.nested(DCTERMS.contributor, FOAF.Person) as person:
                if spec.get("name"):
                    person.property(RDFS.label, Literal(spec["name"]))
                if spec.get("email"):
                    person.property(FOAF.mbox, iri("mailto:" + spec["email"], "author email"))
                if spec.get("website"):
                    person.property(FOAF.homepage, iri(spec["website"], "author website"))
        self.turtle.statement(dataset_iri, dataset)


def has_term_value(subject):
    return any(key in subject and subject[key] is not None for key in (
        c.YARRRML_VALUE, c.YARRRML_FUNCTION
    ))


def translate_rml(data):
    return RmlTranslation(data).translate()
