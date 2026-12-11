"""Logical views, their fields, joins and structural annotations."""

from rdflib import Literal, RDF

from . import constants as c
from .errors import InvalidMappingError
from .standard_document import RML, keys, mapping, sequence
from .standard_io import choice
from .standard_terms import pairs, term_spec


class Views:
    def __init__(self, document, sources, terms):
        self.document = document
        self.sources = sources
        self.terms = terms
        self.add = document.add
        self.node = document.node
        self.pending_annotations = []

    def build(self, node, spec):
        sources = self.sources.references(spec[c.YARRRML_VIEW_ON])
        if not sources:
            raise InvalidMappingError("A logical view requires a source or view in viewOn")
        self.add(node, RDF.type, RML.LogicalView)
        for source in sources:
            self.add(node, RML.viewOn, source)
        fields = self.fields(node, spec.get(c.YARRRML_FIELDS))
        for key in (c.YARRRML_LEFT_JOIN, c.YARRRML_INNER_JOIN):
            for join in sequence(spec.get(key, [])):
                fields.update(self.join(node, RML[key], join))
        if c.YARRRML_ANNOTATIONS in spec:
            self.pending_annotations.append((node, fields, spec[c.YARRRML_ANNOTATIONS]))

    def fields(self, owner, definitions, joined=False):
        definitions = mapping(definitions, "View fields")
        if not definitions:
            raise InvalidMappingError("A view or a join requires fields")
        names = set()
        for name, value in definitions.items():
            name = str(name)
            if not name.isalnum():
                raise InvalidMappingError(f"A field name must be alphanumeric: {name!r}")
            spec = term_spec(value)
            children = spec.get(c.YARRRML_FIELDS)
            expression = spec.get(c.YARRRML_VALUE) is not None or c.YARRRML_FUNCTION in spec
            if (joined and children is not None) or (not expression and not children):
                raise InvalidMappingError(f"Invalid value or nested fields for field {name!r}")
            iterator = spec.get(c.YARRRML_ITERATOR)
            formulation = spec.get(c.YARRRML_REFERENCE_FORMULATION)
            iterable = iterator is not None or formulation is not None
            field = self.node(owner, RML.field, RML.IterableField if iterable else RML.ExpressionField)
            self.add(field, RML.fieldName, Literal(name))
            if expression:
                self.terms.term(field, spec, "field")
            if iterator is not None:
                self.add(field, RML.iterator, Literal(iterator))
            if formulation is not None:
                self.add(field, RML.referenceFormulation, RML[choice(
                    c.STANDARD_REFERENCE_FORMULATIONS, "reference formulation", formulation.lower()
                )])
            if children is not None:
                names.update(f"{name}.{child}" for child in self.fields(field, children))
            names.add(name)
        return names

    def join(self, owner, prop, definition):
        spec = keys(mapping(definition, "View join"), c.YARRRML_CONDITIONS)
        parent = self.parent_view(spec.get(c.YARRRML_PARENT))
        join = self.node(owner, prop)
        self.add(join, RML.parentLogicalView, parent)
        self.terms.joins(join, pairs(spec.get(c.YARRRML_CONDITIONS), "A view join condition"))
        return self.fields(join, spec.get(c.YARRRML_FIELDS), joined=True)

    def parent_view(self, name):
        if not isinstance(name, str) or name not in self.sources.definitions:
            raise InvalidMappingError(f"Undefined view: {name!r}")
        views = self.sources.resolve(name)
        if len(views) != 1 or (views[0], RDF.type, RML.LogicalView) not in self.document.graph:
            raise InvalidMappingError(f"A view is required: {name!r}")
        return views[0]

    def annotations(self):
        names = {node: fields for node, fields, _ in self.pending_annotations}
        keys_by_view = {}
        references = []
        for view, fields, definitions in self.pending_annotations:
            primary_keys = 0
            for definition in sequence(definitions):
                spec = mapping(definition, "Structural annotation")
                kinds = set(c.STANDARD_ANNOTATIONS) & spec.keys()
                if len(kinds) != 1:
                    raise InvalidMappingError("An annotation requires exactly one annotation key")
                kind = kinds.pop()
                on_fields = sequence(spec[kind])
                self.check_fields(on_fields, fields)
                node = self.node(view, RML.structuralAnnotation, RML[c.STANDARD_ANNOTATIONS[kind]])
                self.document.collection(node, RML.onFields, [Literal(f) for f in on_fields])
                if kind in {"primaryKey", "unique"}:
                    keys_by_view.setdefault(view, set()).add(frozenset(on_fields))
                if kind == "primaryKey":
                    primary_keys += 1
                if kind in {"foreignKey", "inclusion"}:
                    references.append((node, kind, len(on_fields), spec))
            if primary_keys > 1:
                raise InvalidMappingError("A view can have only one primaryKey annotation")

        for node, kind, arity, spec in references:
            target = self.parent_view(spec.get(c.YARRRML_TARGET_VIEW))
            fields = sequence(spec.get(c.YARRRML_TARGET_FIELDS))
            self.check_fields(fields, names.get(target, set()))
            if len(fields) != arity:
                raise InvalidMappingError("The annotation and its target require the same number of fields")
            if kind == "foreignKey" and frozenset(fields) not in keys_by_view.get(target, set()):
                raise InvalidMappingError("A foreignKey requires unique or primaryKey target fields")
            self.add(node, RML.targetView, target)
            self.document.collection(node, RML.targetFields, [Literal(f) for f in fields])

    @staticmethod
    def check_fields(fields, known):
        if not fields or any(not isinstance(field, str) or field not in known for field in fields):
            raise InvalidMappingError(f"Unknown annotation fields: {fields!r}")
