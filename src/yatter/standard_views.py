"""Write logical views, their fields, joins and structural annotations."""

from rdflib import Literal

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
        self.named_fields = {}
        self.unique_fields = {}
        self.annotation_targets = []

    def build(self, spec, name=None):
        on = spec[c.YARRRML_VIEW_ON]
        if (isinstance(on, list) and 1 <= len(on) <= 2 and all(isinstance(item, str) for item in on)
                and on[0] not in self.sources.definitions):
            sources = self.sources.build(on)
        else:
            sources = self.sources.references(on)
        if len(sources) != 1:
            raise InvalidMappingError("A logical view requires exactly one source or view in viewOn")

        view = self.document.turtle.block()
        view.types(RML.LogicalView)
        view.property(RML.viewOn, sources[0])
        fields = self.fields(view, spec.get(c.YARRRML_FIELDS))
        for key in (c.YARRRML_LEFT_JOIN, c.YARRRML_INNER_JOIN):
            for join in sequence(spec.get(key, [])):
                fields.update(self.join(view, RML[key], join))
        if name is not None:
            self.named_fields[name] = fields
        if c.YARRRML_ANNOTATIONS in spec:
            self.annotations(view, fields, spec[c.YARRRML_ANNOTATIONS], name)
        return view

    def fields(self, owner, definitions, joined=False):
        definitions = mapping(definitions, "View fields")
        if not definitions:
            raise InvalidMappingError("A view or a join requires fields")
        names = set()
        for name, value in definitions.items():
            name = str(name)
            if not name.isascii() or not name.isalnum():
                raise InvalidMappingError(f"A field name must be alphanumeric: {name!r}")
            spec = term_spec(value)
            children = spec.get(c.YARRRML_FIELDS)
            expression = spec.get(c.YARRRML_VALUE) is not None or c.YARRRML_FUNCTION in spec
            if (joined and children is not None) or (not expression and not children):
                raise InvalidMappingError(f"Invalid value or nested fields for field {name!r}")
            iterator = spec.get(c.YARRRML_ITERATOR)
            formulation = spec.get(c.YARRRML_REFERENCE_FORMULATION)
            klass = RML.IterableField if iterator is not None or formulation is not None else RML.ExpressionField
            with owner.nested(RML.field, klass) as field:
                field.property(RML.fieldName, Literal(name))
                if expression:
                    self.terms.term(field, spec, "field")
                if iterator is not None:
                    field.property(RML.iterator, Literal(iterator))
                if formulation is not None:
                    field.property(RML.referenceFormulation, RML[choice(
                        c.STANDARD_REFERENCE_FORMULATIONS, "reference formulation", formulation.lower()
                    )])
                if children is not None:
                    names.update(f"{name}.{child}" for child in self.fields(field, children))
            names.add(name)
        return names

    def join(self, owner, prop, definition):
        spec = keys(mapping(definition, "View join"), c.YARRRML_CONDITIONS)
        parent_name = spec.get(c.YARRRML_PARENT)
        self.require_view(parent_name)
        parent, = self.sources.resolve(parent_name)
        with owner.nested(prop) as join:
            join.property(RML.parentLogicalView, parent)
            self.terms.joins(join, pairs(spec.get(c.YARRRML_CONDITIONS), "A view join condition"))
            return self.fields(join, spec.get(c.YARRRML_FIELDS), joined=True)

    def require_view(self, name):
        if not isinstance(name, str) or name not in self.sources.definitions:
            raise InvalidMappingError(f"Undefined view: {name!r}")
        definition = self.sources.definitions[name]
        if not isinstance(definition, dict) or c.YARRRML_VIEW_ON not in definition:
            raise InvalidMappingError(f"A view is required: {name!r}")

    def annotations(self, view, fields, definitions, name):
        primary_keys = 0
        for definition in sequence(definitions):
            spec = mapping(definition, "Structural annotation")
            kinds = set(c.STANDARD_ANNOTATIONS) & spec.keys()
            if len(kinds) != 1:
                raise InvalidMappingError("An annotation requires exactly one annotation key")
            kind = kinds.pop()
            on_fields = sequence(spec[kind])
            self.check_fields(on_fields, fields)
            with view.nested(RML.structuralAnnotation, RML[c.STANDARD_ANNOTATIONS[kind]]) as annotation:
                annotation.collection(RML.onFields, [Literal(f) for f in on_fields])
                if kind in {"primaryKey", "unique"} and name is not None:
                    self.unique_fields.setdefault(name, set()).add(frozenset(on_fields))
                if kind == "primaryKey":
                    primary_keys += 1
                if kind in {"foreignKey", "inclusion"}:
                    target = spec.get(c.YARRRML_TARGET_VIEW)
                    self.require_view(target)
                    target_fields = sequence(spec.get(c.YARRRML_TARGET_FIELDS))
                    if len(target_fields) != len(on_fields):
                        raise InvalidMappingError("The annotation and its target require the same number of fields")
                    annotation.property(RML.targetView, self.document.rule_iri(target))
                    annotation.collection(RML.targetFields, [Literal(f) for f in target_fields])
                    self.annotation_targets.append((kind, target, target_fields))
        if primary_keys > 1:
            raise InvalidMappingError("A view can have only one primaryKey annotation")

    def validate_annotation_targets(self):
        for kind, target, fields in self.annotation_targets:
            self.check_fields(fields, self.named_fields[target])
            if kind == "foreignKey" and frozenset(fields) not in self.unique_fields.get(target, set()):
                raise InvalidMappingError("A foreignKey requires unique or primaryKey target fields")

    @staticmethod
    def check_fields(fields, known):
        if not fields or any(not isinstance(field, str) or field not in known for field in fields):
            raise InvalidMappingError(f"Unknown annotation fields: {fields!r}")
